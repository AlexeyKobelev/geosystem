import numpy as np
import pandas as pd
import h3
from threadpoolctl import threadpool_limits
N_THREADS = 2


def matrix(frame, cols): return frame[cols].to_numpy(dtype=np.float32)


def logit(p):
    p=np.clip(np.asarray(p,dtype=float),1e-7,1-1e-7)
    return np.log(p/(1-p)).reshape(-1,1)


def apply_cal(cal,p): return np.asarray(p) if cal is None else cal.predict_proba(logit(p))[:,1]


def predict_chain(bundle,frame):
    with threadpool_limits(limits=N_THREADS):
        x=matrix(frame,bundle['features'])
        conditional=[apply_cal(s['calibrator'],s['model'].predict_proba(x)[:,1]) for s in bundle['stages']]
    p=np.cumprod(np.column_stack(conditional),axis=1)
    assert np.isfinite(p).all() and (p[:,2]<=p[:,1]).all() and (p[:,1]<=p[:,0]).all()
    return p


def predict_poisson(frame,prior):
    rates=frame[['event_count_prev_10y','strong_count_prev_10y','strong7_count_prev_10y']].to_numpy(float)/10
    return -np.expm1(-(rates+prior))


def predict_direct(bundle,frame):
    p=predict_chain(bundle['chain'],frame)
    with threadpool_limits(limits=N_THREADS):
        direct=apply_cal(bundle['calibrator'],bundle['model'].predict_proba(matrix(frame,bundle['features']))[:,1])
    conditional7=np.divide(p[:,2],p[:,1],out=np.zeros(len(p)),where=p[:,1]>0)
    p[:,1]=np.minimum(p[:,0],direct); p[:,2]=p[:,1]*conditional7
    return p


def predict_class(bundle,frame):
    if bundle['kind']=='poisson': return predict_poisson(frame,bundle['prior'])
    if bundle['kind']=='direct': return predict_direct(bundle,frame)
    return predict_chain(bundle,frame)


def predict_quantiles(bundle,frame):
    if bundle['kind']=='empirical': p=np.tile(bundle['q'],(len(frame),1))
    else:
        with threadpool_limits(limits=N_THREADS):
            x=matrix(frame,bundle['features']); p=np.column_stack([m.predict(x) for m in bundle['models']])
    # Перестановка устраняет пересечение квантилей; не гарантирует калибровку.
    p=np.maximum(np.sort(p,axis=1),bundle['minimum'])
    assert (np.diff(p,axis=1)>=0).all()
    return p


def interval(bundle,p): return np.maximum(bundle['minimum'],p[:,0]-bundle['delta']),p[:,3]+bundle['delta']


def build_panel(events, static, start=1980, end=2025, min_mag=5.2, strong_mag=6., windows=(1,3,5,10)):
    # Однозначное соответствие ключа (cell_id, year) позиции массива.
    if not static.cell_id.is_unique: raise ValueError('Дубликаты cell_id в статической сетке')
    cells = static.cell_id.astype(str).to_numpy()
    years = np.arange(start,end+1,dtype=np.int16)
    shape=(len(cells),len(years)); size=int(np.prod(shape))
    if start>end or any(w<1 or w>=len(years) for w in windows): raise ValueError('Некорректный диапазон/окна')
    if events.cell_id.isna().any(): raise ValueError('События без cell_id')
    event_year=pd.to_numeric(events.year,errors='raise')
    if not (np.isfinite(event_year).all() and event_year.eq(np.floor(event_year)).all()): raise ValueError('Некорректные годы')
    e=events.loc[event_year.between(start,end),['cell_id','year','magnitude','depth']].copy()
    e['year']=pd.to_numeric(e.year,errors='raise').astype(int)
    e['cell_id']=e.cell_id.astype(str)
    e['magnitude']=pd.to_numeric(e.magnitude,errors='raise')
    e['depth']=pd.to_numeric(e.depth,errors='raise')
    cell_ix=pd.Index(cells).get_indexer(e.cell_id)
    if (cell_ix<0).any(): raise ValueError('События вне глобальной сетки H3')
    address=cell_ix.astype(np.int64)*len(years)+(e.year.to_numpy(dtype=np.int64)-start)
    mag=e.magnitude.to_numpy(dtype=float); depth=e.depth.to_numpy(dtype=float)
    finite=np.isfinite(mag); known=finite & (mag>=min_mag); strong=finite & (mag>=strong_mag); m7=finite & (mag>=7.)
    depth_ok=known & np.isfinite(depth) & (depth>=0) & (depth<=700)
    def counts(mask): return np.bincount(address[mask],minlength=size).reshape(shape).astype(float)
    def sums(mask,values): return np.bincount(address[mask],weights=values[mask],minlength=size).reshape(shape)
    max_flat=np.full(size,-np.inf); np.maximum.at(max_flat,address[known],mag[known]); max_flat[np.isneginf(max_flat)]=np.nan
    moment=np.zeros(len(e)); moment[known]=10**(1.5*(mag[known]-min_mag))
    arr={'count':counts(known),'strong':counts(strong),'m7':counts(m7),'unknown':counts(~finite),
         'max_mag':max_flat.reshape(shape),'mag_sum':sums(known,mag),'depth_sum':sums(depth_ok,depth),
         'depth_n':counts(depth_ok),'shallow_n':counts(depth_ok & (depth<70)),'moment_sum':sums(known,moment)}
    if int(arr['count'].sum())!=int(known.sum()): raise ValueError('Потеря событий при агрегации')
    out=pd.DataFrame({'cell_id':pd.Categorical(np.repeat(cells,len(years))), 'year':np.tile(years,len(cells))})
    hist_cols=[]
    def put(name, v):
        out[name]=v.ravel().astype('float32'); hist_cols.append(name)
    def sum_window(x,w):
        cum=np.concatenate([np.zeros((x.shape[0],1)),np.cumsum(x,axis=1)],axis=1)
        dest=np.full(x.shape,np.nan)
        dest[:,w:]=cum[:,w:-1]-cum[:,:-w-1]
        return dest
    def max_window(x,w):
        z=np.lib.stride_tricks.sliding_window_view(np.where(np.isnan(x),-np.inf,x),w,axis=1)
        v=z.max(axis=-1)[:,:-1]; dest=np.full(x.shape,np.nan); dest[:,w:]=np.where(np.isneginf(v),np.nan,v); return dest
    def safe_ratio(a,b):
        return np.divide(a,b,out=np.full_like(a,np.nan),where=b>0)
    for w in windows:
        count=sum_window(arr['count'],w); dn=sum_window(arr['depth_n'],w)
        put(f'event_count_prev_{w}y',count)
        put(f'strong_count_prev_{w}y',sum_window(arr['strong'],w))
        put(f'max_mag_prev_{w}y',max_window(arr['max_mag'],w))
        put(f'mean_mag_prev_{w}y',safe_ratio(sum_window(arr['mag_sum'],w),count))
        put(f'mean_depth_prev_{w}y',safe_ratio(sum_window(arr['depth_sum'],w),dn))
        put(f'shallow_ratio_prev_{w}y',safe_ratio(sum_window(arr['shallow_n'],w),dn))
        put(f'active_years_prev_{w}y',sum_window((arr['count']>0).astype(float),w))
        put(f'log_moment_proxy_prev_{w}y',np.log1p(sum_window(arr['moment_sum'],w)))
        put(f'unknown_mw_prev_{w}y',sum_window(arr['unknown'],w))
    put('longrun_event_rate', np.column_stack([np.full(len(cells),np.nan),np.cumsum(arr['count'],axis=1)[:,:-1]/np.arange(1,len(years))]))
    put('longrun_strong_rate', np.column_stack([np.full(len(cells),np.nan),np.cumsum(arr['strong'],axis=1)[:,:-1]/np.arange(1,len(years))]))
    # Пространственный соседний сигнал: сумма предыдущего года по кольцу H3 k=1.
    # Текущий год и будущие события нигде не входят в признаки.
    positions={c:i for i,c in enumerate(cells)}
    neighbor=np.zeros(shape)
    for i,c in enumerate(cells):
        ids=[positions[k] for k in h3.grid_disk(c,1) if k!=c and k in positions]
        if ids: neighbor[i]=arr['count'][ids].sum(axis=0)
    put('neighbor_count_prev_1y',sum_window(neighbor,1))
    put('neighbor_count_prev_5y',sum_window(neighbor,5))
    out['observed_max_mag']=arr['max_mag'].ravel()
    out['observed_m7_count']=arr['m7'].ravel().astype('int32')
    out['observed_count']=arr['count'].ravel().astype('int32')
    out['observed_strong_count']=arr['strong'].ravel().astype('int32')
    out['observed_unknown_mw']=arr['unknown'].ravel().astype('int32')
    out['target_event_m6']=np.where(arr['strong']>0,1,np.where(arr['unknown']>0,np.nan,0)).ravel().astype('float32')
    out['target_max_magnitude']=np.where(arr['unknown']>0,np.nan,arr['max_mag']).ravel()
    # Проверка отсутствия сдвига: для t агрегат равен ровно счётчику t-1.
    assert np.array_equal(out['event_count_prev_1y'].to_numpy().reshape(shape)[:,1:],arr['count'][:,:-1])
    return out, hist_cols


def low_magnitude_features(events, frame, cells, history_start=1980, include_targets=False):
    """История Mw >= 4.5 и 5.0 строго до прогнозного года; ключ cell_id/year."""
    cells = pd.Index(pd.Series(cells).astype(str), name='cell_id')
    end = int(frame['year'].max())
    years = np.arange(history_start, end + 1)
    width = len(years)
    if not cells.is_unique or frame[['cell_id', 'year']].duplicated().any():
        raise ValueError('Неоднозначные ключи ячеек/лет')
    f_idx = cells.get_indexer(frame['cell_id'].astype(str))
    f_year = frame['year'].to_numpy(int) - history_start
    if (f_idx < 0).any() or (f_year < 10).any():
        raise ValueError('Неизвестная ячейка или отсутствует 10-летняя история')
    event_year = pd.to_numeric(events['year'], errors='raise')
    e = events.loc[event_year.between(history_start, end), ['cell_id', 'year', 'magnitude']]
    e_idx = cells.get_indexer(e['cell_id'].astype(str))
    if (e_idx < 0).any():
        raise ValueError('События вне сетки')
    address = e_idx * width + e['year'].to_numpy(int) - history_start
    magnitude = e['magnitude'].to_numpy(float)
    finite = np.isfinite(magnitude)
    size = len(cells) * width
    selected_address = f_idx * width + f_year
    features, targets = {}, {}
    unknown = np.bincount(address[~finite], minlength=size)[selected_address] > 0
    for threshold, key in [(4.5, 'm45'), (5.0, 'm50')]:
        exceed = finite & (magnitude >= threshold)
        counts = np.bincount(address[exceed], minlength=size).reshape(len(cells), width)
        cumulative = np.column_stack([np.zeros(len(cells), dtype=np.int64), counts.cumsum(axis=1)])
        # Интервалы [год - w, год): без текущего года.
        for w in (1, 3, 5, 10):
            v = cumulative[f_idx, f_year] - cumulative[f_idx, f_year - w]
            features[f'{key}_count_prev_{w}y'] = v.astype('float32')
        features[f'{key}_longrun_rate'] = (cumulative[f_idx, f_year] / f_year).astype('float32')
        if include_targets:
            now = counts[f_idx, f_year]
            targets[f'target_{key}'] = np.where(now > 0, 1, np.where(unknown, np.nan, 0)).astype('float32')
    if include_targets:
        max_mag = np.full(size, -np.inf)
        selected = finite & (magnitude >= 4.5)
        np.maximum.at(max_mag, address[selected], magnitude[selected])
        actual = max_mag[selected_address]
        actual[~np.isfinite(actual) | unknown] = np.nan
        targets['target_max_low'] = actual
    return pd.DataFrame(features, index=frame.index), pd.DataFrame(targets, index=frame.index)

def predict_all_classifiers(bundle, frame):
    # Проверенная цепочка Mw >= 5.2, 6, 7 остаётся неизменной.
    original = predict_class(bundle['classifier'], frame)
    p = {key: original[:, i] for i, key in enumerate(('m52', 'm6', 'm7'))}
    # P(X>=a) = P(X>=b) + (1-P(X>=b))*P(X>=a | X<b), a<b.
    for stage in bundle['lower_stages']:
        with threadpool_limits(limits=N_THREADS):
            cond = apply_cal(stage['calibrator'], stage['model'].predict_proba(matrix(frame, stage['features']))[:,1])
        prev = p[stage['parent']]
        p[stage['key']] = np.clip(prev + (1 - prev) * cond, prev, 1.)
    result = np.column_stack([p[key] for key in bundle['target_order']])
    if not np.isfinite(result).all() or (np.diff(result, axis=1) > 1e-12).any():
        raise ValueError('Вероятности превышений не согласованы')
    return result

def model_feature_columns(bundle):
    classifier = bundle['classifier']
    cols = (classifier['features'] if classifier['kind'] != 'poisson' else
            ['event_count_prev_10y', 'strong_count_prev_10y', 'strong7_count_prev_10y'])
    items = [*cols]
    for stage in bundle['lower_stages']:
        items.extend(stage['features'])
    for regressor in bundle['regressors'].values():
        items.extend(regressor.get('features', []))
    return list(dict.fromkeys(items))


def predict_seismic(bundle, frame):
    """Возвращает годовые вероятности и условные квантили для готовых признаков H3."""
    required = ['cell_id', 'year', 'center_lat', 'center_lon', 'prior_mc'] + model_feature_columns(bundle)
    missing = set(required) - set(frame.columns)
    if missing:
        raise ValueError(f'Отсутствуют признаки: {sorted(missing)}')
    out = frame[['cell_id', 'year', 'center_lat', 'center_lon', 'prior_mc']].copy()
    p = predict_all_classifiers(bundle, frame)
    for i, key in enumerate(bundle['target_order']):
        minimum = bundle['magnitudes'][key]
        out[f'p_{key}'] = p[:, i]
        t = bundle['thresholds_by_target'][key]
        out[f'priority_{key}'] = np.select([p[:, i] >= t['priority'], p[:, i] >= t['review']],
                                          ['priority', 'review'], default='lower_priority')
        out[f'mc_status_{key}'] = np.select([out.prior_mc.isna(), out.prior_mc.le(minimum + 1e-6)],
            ['unknown', 'estimated_below_threshold'], default='estimated_above_threshold')
    for scenario, regressor in bundle['regressors'].items():
        q = predict_quantiles(regressor, frame)
        lo, hi = interval(regressor, q)
        out[[f'{scenario}_q05', f'{scenario}_q50', f'{scenario}_q90', f'{scenario}_q95']] = q
        out[f'{scenario}_lo90'] = lo
        out[f'{scenario}_hi90'] = hi
    out['screening_priority'] = out['priority_m6']
    return out


def predict_location(bundle, features, latitude, longitude, year=None):
    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        raise ValueError('Некорректные координаты')
    cell = h3.latlng_to_cell(latitude, longitude, bundle['resolution'])
    f = features.loc[features['cell_id'].astype(str).eq(cell)]
    if year is not None:
        f = f.loc[f.year.eq(year)]
    if len(f) != 1:
        raise ValueError('В таблице признаков должна быть одна строка для ячейки и выбранного года')
    return predict_seismic(bundle, f)

def build_forecast_features(bundle, events, static, year, last_complete_year):
    """Создаёт новый срез. last_complete_year задаётся явно по паспорту каталога."""
    if int(last_complete_year) != int(year) - 1:
        raise ValueError('Для прогноза нужен полный каталог до конца предыдущего года')
    if year < bundle['history_start'] + 10:
        raise ValueError('Недостаточно исторических лет')
    if events.year.max() < last_complete_year:
        raise ValueError('В каталоге отсутствует заявленный последний полный год')
    hist = events.loc[events.year.lt(year)].copy()
    start = bundle['history_start']
    windows = tuple(bundle['windows'])
    recent, hist_cols = build_panel(hist, static, year - max(windows), year, 5.2, 6., windows)
    f = recent.loc[recent.year.eq(year), ['cell_id', 'year'] + hist_cols].copy().reset_index(drop=True)
    del recent
    for threshold, col in [(5.2, 'longrun_event_rate'), (6., 'longrun_strong_rate'), (7., 'strong7_count_prev_10y')]:
        start_count = year - 10 if threshold == 7 else start
        counts = hist.loc[hist.year.ge(start_count) & hist.magnitude.ge(threshold)].groupby('cell_id').size()
        v = f.cell_id.astype(str).map(counts).fillna(0).to_numpy(float)
        f[col] = (v if threshold == 7 else v / (year - start)).astype('float32')
    extra, _ = low_magnitude_features(hist, f, static.cell_id, start)
    f = pd.concat([f, extra], axis=1)
    lookup = static.set_index('cell_id')
    for c in model_feature_columns(bundle) + ['center_lat', 'center_lon']:
        if c not in f:
            if c not in lookup:
                raise ValueError(f'В статическом слое отсутствует {c}')
            f[c] = f.cell_id.astype(str).map(lookup[c]).astype('float32')
    # Та же диагностическая оценка MAXC + 0.2 по предшествующим 10 годам, что в ноутбуке.
    e = hist.loc[hist.year.between(year - 10, year - 1), ['latitude', 'longitude', 'magnitude']].dropna().copy()
    e['lat_bin'] = np.floor((e.latitude.clip(-90, 89.999999) + 90) / 20).astype(int)
    e['lon_bin'] = np.floor(((e.longitude + 180) % 360) / 20).astype(int)
    e['mag_bin'] = np.floor(e.magnitude / .1 + .5).astype(int)
    groups = ['lat_bin', 'lon_bin']
    q = e.groupby(groups + ['mag_bin']).size().rename('n').reset_index()
    totals = q.groupby(groups).n.sum()
    modes = q.sort_values(['n', 'mag_bin'], ascending=[False, True]).drop_duplicates(groups).set_index(groups)
    mc = (modes.mag_bin * .1 + .2).where(totals.ge(100))
    keys = pd.MultiIndex.from_arrays([np.floor((f.center_lat.clip(-90, 89.999999)+90)/20).astype(int),
                                     np.floor(((f.center_lon+180)%360)/20).astype(int)], names=groups)
    f['prior_mc'] = mc.reindex(keys).to_numpy(float)
    return f