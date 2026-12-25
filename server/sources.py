"""Запросы к фиксированным источникам. Границы интервалов в UTC."""

import time
from datetime import date, datetime, timedelta, timezone

import httpx

USGS = "https://earthquake.usgs.gov/fdsnws/event/1/query"
EMSC = "https://www.seismicportal.eu/fdsnws/event/1/query"
LIMIT = 16 * 1024**2


class SourceError(Exception):
    pass


def fetch(url, params):
    for attempt in range(3):
        try:
            with httpx.stream(
                "GET", url, params=params, timeout=httpx.Timeout(35, connect=10)
            ) as res:
                if res.status_code == 204:
                    return b""
                res.raise_for_status()
                buf = bytearray()
                for chunk in res.iter_bytes():
                    if len(buf) + len(chunk) > LIMIT:
                        raise SourceError("Ответ слишком большой. Сократите интервал.")
                    buf.extend(chunk)
                if not buf:
                    raise SourceError("Источник вернул пустой документ.")
                return bytes(buf)
        except httpx.HTTPError as ex:
            if attempt == 2 or (
                isinstance(ex, httpx.HTTPStatusError)
                and ex.response.status_code in {400, 403, 404}
            ):
                raise SourceError(
                    f"Ошибка запроса {url} ({type(ex).__name__})."
                ) from ex
            time.sleep(2**attempt)


def usgs(start: date, stop: date):
    return fetch(
        USGS,
        dict(
            format="csv",
            starttime=start.isoformat(),
            endtime=stop.isoformat(),
            minmagnitude=4,
            eventtype="earthquake",
            orderby="time-asc",
        ),
    )


def emsc():
    return fetch(EMSC, dict(format="json", limit=100, minmag=4))


def today():
    return datetime.now(timezone.utc).date()


def month_range(year, month):
    start = date(year, month, 1)
    return start, (start + timedelta(days=32)).replace(day=1)
