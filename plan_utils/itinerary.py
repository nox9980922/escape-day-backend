"""
把一天的行程排出來：每段路的七種交通方式（加步行）、最快的是哪個、來不來得及，
再加上沿路美食與住宿推薦。結果不存，每次按「規劃」都重新算（Google 的資料不能存）。

分兩個階段呼叫 Google，同一階段的請求同時發出：
  第一階段（路線）：每段路 DRIVE、TWO_WHEELER、WALK，加上四次 TRANSIT：
      不限車種（含混搭，並要求替代路線）、只搭捷運輕軌、只搭公車、只搭火車（含高鐵）。
      只限一種車種的那幾次，是為了「每一類都有答案」：不限車種時 Google 只回它覺得
      最好的幾條，捷運最快時你就看不到公車要多久。
  第二階段（美食、住宿）：要用到第一階段的路線（polyline）與各站座標。

★ 第一階段的費用一次預約（maps_utils/quota.py）；第二階段額度不夠時跳過並提醒，
  不讓整份行程失敗：交通才是主角。
★ 少了金鑰（NotConfigured）或 Google 整體配額用完，整份直接失敗並說明原因；
  其他錯誤只影響那一個選項，顯示成「這段沒有」加上原因。
"""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from urllib.parse import urlencode

from errors import ApiError, BadRequest, NotConfigured, QuotaExceeded
from maps_utils import places, routes
from plan_utils import clock, counties, food, geo, legs as legs_mod, modes, shared_scooter, stay, transit

log = logging.getLogger(__name__)

MAX_WORKERS = 8

_TRANSIT_JOBS = ("transit_any", "transit_mrt", "transit_bus", "transit_train")


@dataclass
class Stop:
    kind: str  # origin / room / end
    label: str
    point: dict  # {"query": 地址或名稱, "placeId": 可省略}
    county: str | None
    start: datetime | None = None
    end: datetime | None = None
    duration_min: int | None = None
    room_id: int | None = None
    room_name: str = ""
    location: geo.LatLng | None = None


@dataclass
class Leg:
    index: int
    src: Stop
    dst: Stop
    earliest: datetime
    deadline: datetime | None
    results: dict = field(default_factory=dict)
    options: list = field(default_factory=list)
    fastest: legs_mod.Option | None = None
    drive: dict | None = None
    food: list = field(default_factory=list)
    gap_food: list = field(default_factory=list)


# ---------------------------------------------------------------- 行程 → 站點

def build_stops(trip: dict, rooms: dict[int, dict]) -> list[Stop]:
    day = date.fromisoformat(trip["date"])
    data = trip["data"]
    stops: list[Stop] = []

    origin = data.get("origin")
    if origin:
        text = origin["address"] or origin["label"]
        stops.append(Stop(
            kind="origin",
            label=origin["label"] or origin["address"],
            point={"query": text, "placeId": origin.get("placeId")},
            county=counties.county_of_address(origin["address"]),
            start=clock.at(day, origin["departAt"]),
        ))

    for i, booking in enumerate(data["bookings"]):
        tag = f"第 {i + 1} 場"
        room = None
        if booking.get("roomId") is not None:
            room = rooms.get(booking["roomId"])
            if room is None:
                raise BadRequest(f"{tag}選的密室已經被刪除了，請重新選一間。")
        label = booking.get("label") or (f"{room['studio_name']}・{room['name']}" if room else booking["address"])
        address = booking.get("address") or (room["address"] if room else "")
        place_id = booking.get("placeId") or (room["place_id"] if room else None)
        if not address and not place_id:
            raise BadRequest(f"{tag}（{label}）沒有地址，請補上地址或在密室資料裡補。")
        duration = booking.get("durationMin") or (room["duration_min"] if room else None)
        if not duration:
            raise BadRequest(f"{tag}（{label}）不知道要玩多久，請填時數（分鐘）。")
        start = clock.at(day, booking["start"])
        stops.append(Stop(
            kind="room",
            label=label,
            point={"query": address or label, "placeId": place_id},
            county=counties.county_of_address(address) or (room["county"] if room else None),
            start=start,
            end=start + timedelta(minutes=duration),
            duration_min=duration,
            room_id=room["id"] if room else None,
            room_name=room["name"] if room else "",
        ))

    end = data.get("end")
    if end:
        stops.append(Stop(
            kind="end",
            label=end["label"] or end["address"],
            point={"query": end["address"] or end["label"], "placeId": end.get("placeId")},
            county=counties.county_of_address(end["address"]),
        ))
    return stops


def build_legs(stops: list[Stop], arrive_early_min: int) -> list[Leg]:
    out = []
    for i in range(len(stops) - 1):
        src, dst = stops[i], stops[i + 1]
        earliest = src.end if src.kind == "room" else src.start
        deadline = dst.start - timedelta(minutes=arrive_early_min) if dst.kind == "room" else None
        out.append(Leg(index=i, src=src, dst=dst, earliest=earliest, deadline=deadline))
    return out


# ---------------------------------------------------------------- 規劃

class Planner:
    def __init__(self, maps, meter, now: datetime):
        self.maps = maps
        self.meter = meter
        self.now = now
        self.warnings: list[str] = []

    def plan(self, trip: dict, rooms: dict[int, dict]) -> dict:
        data = trip["data"]
        enabled = set(data["modes"])
        county = counties.get(trip["county"])
        stops = build_stops(trip, rooms)
        legs = build_legs(stops, data["arriveEarlyMin"])
        transit_note = self._transit_note(date.fromisoformat(trip["date"]))

        for leg in legs:
            if leg.deadline is not None and leg.deadline < leg.earliest:
                self.warnings.append(
                    f"「{leg.dst.label}」{clock.hhmm(leg.dst.start)} 開始，但前一站最早 "
                    f"{clock.hhmm(leg.earliest)} 才能出發（含提早 {data['arriveEarlyMin']} 分到），時間對不上。"
                )
        if legs and legs[0].earliest < self.now:
            self.warnings.append("這一天的時間已經過了，開車與騎車的時間是用現在的路況估的。")

        # 第一階段：路線
        jobs = self._route_jobs(legs, enabled, transit_ok=not transit_note)
        self.meter.reserve(len(jobs))
        outcomes = self._run(jobs, self._route_job)
        for (leg, name, _), outcome in zip(jobs, outcomes):
            leg.results[name] = outcome
        fatal = next((o for o in outcomes if isinstance(o, NotConfigured)
                      or (isinstance(o, QuotaExceeded) and o.code == "maps_quota")), None)
        if fatal:
            raise fatal

        self._locate(stops, legs)
        for stop in stops:
            if stop.county is None and stop.location is not None:
                stop.county = _county_at(stop.location, trip["county"])
        for leg in legs:
            self._build_options(leg, enabled, transit_note)
        if transit_note and enabled & set(modes.TRANSIT_KEYS):
            self.warnings.append(transit_note)

        # 第二階段：美食、住宿
        stay_result = self._phase_two(trip, county, stops, legs)

        return {
            "date": trip["date"],
            "county": trip["county"],
            "countyName": county.name,
            "generatedAt": clock.iso(self.now),
            "arriveEarlyMin": data["arriveEarlyMin"],
            "stops": [_stop_json(s) for s in stops],
            "legs": [self._leg_json(leg) for leg in legs],
            "stay": stay_result,
            "warnings": self.warnings,
            "sharedScooterCheckedOn": shared_scooter.CHECKED_ON,
        }

    # -- 第一階段 -------------------------------------------------------

    def _transit_note(self, day: date) -> str:
        days = (day - self.now.date()).days
        if days > routes.TRANSIT_DAYS_AHEAD:
            return f"Google 的大眾運輸班次只查得到 {routes.TRANSIT_DAYS_AHEAD} 天內，這天太遠了，等近一點再查。"
        if days < -routes.TRANSIT_DAYS_BEHIND:
            return "這天已經過了一週以上，查不到當時的大眾運輸班次。"
        return ""

    @staticmethod
    def _route_jobs(legs: list[Leg], enabled: set[str], *, transit_ok: bool) -> list[tuple]:
        jobs: list[tuple] = []
        for leg in legs:
            jobs.append((leg, "drive", {"travel_mode": "DRIVE"}))
            if enabled & {"scooter", "shared-scooter"}:
                jobs.append((leg, "two_wheeler", {"travel_mode": "TWO_WHEELER"}))
            if "walk" in enabled:
                jobs.append((leg, "walk", {"travel_mode": "WALK"}))
            if transit_ok and enabled & set(modes.TRANSIT_KEYS):
                jobs.append((leg, "transit_any", {"travel_mode": "TRANSIT", "alternatives": True}))
                if "mrt" in enabled:
                    jobs.append((leg, "transit_mrt", {"travel_mode": "TRANSIT", "transit_modes": ("SUBWAY", "LIGHT_RAIL")}))
                if "bus" in enabled:
                    jobs.append((leg, "transit_bus", {"travel_mode": "TRANSIT", "transit_modes": ("BUS",)}))
                if enabled & {"tra", "hsr"}:
                    jobs.append((leg, "transit_train", {"travel_mode": "TRANSIT", "transit_modes": ("TRAIN",),
                                                        "alternatives": True}))
        return jobs

    def _route_job(self, job: tuple) -> list[dict]:
        leg, _, kwargs = job
        return routes.compute(self.maps, leg.src.point, leg.dst.point, departure=leg.earliest, now=self.now, **kwargs)

    @staticmethod
    def _run(jobs: list, fn) -> list:
        if not jobs:
            return []
        with ThreadPoolExecutor(max_workers=min(MAX_WORKERS, len(jobs))) as pool:
            futures = [pool.submit(fn, job) for job in jobs]
            outcomes = []
            for future in futures:
                try:
                    outcomes.append(future.result())
                except ApiError as exc:
                    outcomes.append(exc)
            return outcomes

    @staticmethod
    def _locate(stops: list[Stop], legs: list[Leg]) -> None:
        for leg in legs:
            for name in ("drive", "two_wheeler", "walk", "transit_any"):
                outcome = leg.results.get(name)
                if not isinstance(outcome, list) or not outcome:
                    continue
                route_legs = outcome[0].get("legs") or []
                if not route_legs:
                    continue
                start = geo.latlng(route_legs[0].get("startLocation"))
                end = geo.latlng(route_legs[-1].get("endLocation"))
                if leg.src.location is None and start:
                    leg.src.location = start
                if leg.dst.location is None and end:
                    leg.dst.location = end
                break

    def _build_options(self, leg: Leg, enabled: set[str], transit_note: str) -> None:
        drive = leg.results.get("drive")
        leg.drive = drive[0] if isinstance(drive, list) and drive else None
        best, transit_error = _transit_best(leg)
        options = []
        for key in modes.KEYS:
            if key not in enabled:
                continue
            if key == "drive":
                option = _road("drive", leg.results.get("drive"), leg.earliest)
            elif key == "scooter":
                option = _road("scooter", leg.results.get("two_wheeler"), leg.earliest)
            elif key == "shared-scooter":
                operators = shared_scooter.common_operators(leg.src.county, leg.dst.county)
                if not operators:
                    option = legs_mod.unavailable(key, "這一帶查不到共享機車服務（借、還要在同一家的範圍內）。")
                else:
                    option = _road(key, leg.results.get("two_wheeler"), leg.earliest)
                    option.operators = tuple(operators)
                    if option.available and (option.distance_m or 0) > shared_scooter.MAX_KM * 1000:
                        option = legs_mod.unavailable(
                            key, f"超過 {shared_scooter.MAX_KM} 公里，不建議騎共享機車（電量與計時費用）。")
            elif key == "walk":
                option = _road("walk", leg.results.get("walk"), leg.earliest)
                if option.available and option.travel_min > modes.WALK_MAX_MIN:
                    option = legs_mod.unavailable(
                        key, f"走路要 {clock.minutes_text(option.travel_min)}，超過 {modes.WALK_MAX_MIN} 分鐘就不列。")
            elif transit_note:
                option = legs_mod.unavailable(key, transit_note)
            elif key in best:
                option = legs_mod.transit(key, best[key])
            elif transit_error:
                option = legs_mod.unavailable(key, transit_error)
            else:
                option = legs_mod.unavailable(key, f"這段沒有適合搭{modes.BY_KEY[key].label}的路線。")
            options.append(option)
        leg.options = options
        leg.fastest = legs_mod.fastest(options)

    # -- 第二階段 -------------------------------------------------------

    def _phase_two(self, trip: dict, county: counties.County, stops: list[Stop], legs: list[Leg]) -> dict:
        jobs: list[tuple] = []
        for leg in legs:
            polyline = ((leg.drive or {}).get("polyline") or {}).get("encodedPolyline")
            drive_seconds = clock.seconds((leg.drive or {}).get("duration")) or 0
            if polyline and leg.src.location and drive_seconds >= food.MIN_LEG_MIN * 60:
                for query in food.QUERIES:
                    jobs.append(("food", leg, query))
            fastest = leg.fastest
            if (fastest and leg.deadline and leg.dst.location
                    and clock.floor_minutes(leg.deadline - fastest.arrive_at) >= food.GAP_FOR_NEARBY_MIN):
                jobs.append(("nearby", leg, None))

        last_room = next((s for s in reversed(stops) if s.kind == "room"), None)
        if last_room and last_room.location is None:
            last_room.location = self._lookup(last_room)
        if last_room and last_room.location:
            jobs.append(("stay", last_room, None))
        origin = stops[0] if stops and stops[0].kind == "origin" else None
        far_origin = bool(origin and origin.county and origin.county != trip["county"])
        if far_origin and last_room:
            jobs.append(("station", county, None))

        calls = len(jobs) + (1 if far_origin and last_room else 0)  # 車站要先查座標，多一次
        try:
            self.meter.reserve(calls)
        except QuotaExceeded:
            self.warnings.append("今天的 Google 查詢次數不夠查美食與住宿，這次只排了交通。")
            return {"near": None, "station": None}

        outcomes = self._run(jobs, self._places_job)
        near, station = None, None
        food_failed = False
        for (kind, target, _), outcome in zip(jobs, outcomes):
            if isinstance(outcome, ApiError):
                log.warning("第二階段 %s 失敗：%s", kind, outcome.message)
                if kind in ("food", "nearby"):
                    food_failed = True
                else:
                    self.warnings.append(f"住宿推薦這次沒查到（{outcome.message}）")
                continue
            if kind == "food":
                leg = target
                exclude = {p["placeId"] for p in leg.food}
                leg_start = leg.fastest.leave_at if leg.fastest else leg.earliest
                leg.food = _merge(leg.food, food.along_route(
                    outcome, direct_seconds=clock.seconds(leg.drive.get("staticDuration") or leg.drive.get("duration")),
                    leave_at=leg_start, exclude=exclude))
            elif kind == "nearby":
                leg = target
                leg.gap_food = food.nearby(outcome, center=leg.dst.location, at=leg.fastest.arrive_at,
                                           exclude={p["placeId"] for p in leg.food})
            elif kind == "stay":
                near = {"label": target.label, "hotels": stay.rank(outcome, target.location)}
            elif kind == "station":
                station = outcome
        if food_failed:
            self.warnings.append("有幾段的沿路美食沒查到（Google 暫時有問題），交通的結果不受影響。")
        return {"near": near, "station": station}

    def _lookup(self, stop: Stop) -> geo.LatLng | None:
        """沒有任何路段可以借座標時（只排一場、沒填出發地），用地點搜尋補。"""
        try:
            self.meter.reserve(1)
            data = places.text_search(self.maps, stop.point["query"], fields=places.LOOKUP_FIELDS, page_size=1)
        except ApiError as exc:
            self.warnings.append(f"查不到「{stop.label}」的位置，沒辦法推薦住宿（{exc.message}）")
            return None
        hits = [places.parse_place(p) for p in data.get("places") or []]
        if not hits or not hits[0]["location"]:
            return None
        return (hits[0]["location"]["lat"], hits[0]["location"]["lng"])

    def _places_job(self, job: tuple):
        kind, target, query = job
        if kind == "food":
            polyline = target.drive["polyline"]["encodedPolyline"]
            data = places.text_search(self.maps, query, fields=places.FOOD_FIELDS, along_polyline=polyline,
                                      routing_origin=target.src.location, travel_mode="DRIVE",
                                      min_rating=food.SEARCH_MIN_RATING)
            return places.with_routing(data)
        if kind == "nearby":
            data = places.text_search(self.maps, "美食", fields=places.NEARBY_FOOD_FIELDS,
                                      bias=places.circle(target.dst.location, food.NEARBY_RADIUS_M),
                                      min_rating=food.SEARCH_MIN_RATING)
            return [places.parse_place(p) for p in data.get("places") or []]
        if kind == "stay":
            return self._hotels_near(target.location)
        if kind == "station":
            return self._station_hotels(target)
        raise ValueError(kind)

    def _hotels_near(self, center: geo.LatLng) -> list[dict]:
        data = places.text_search(self.maps, stay.QUERY, fields=places.HOTEL_FIELDS,
                                  bias=places.circle(center, stay.RADIUS_M), included_type=stay.INCLUDED_TYPE,
                                  min_rating=stay.MIN_RATING, routing_origin=center, travel_mode="WALK")
        return places.with_routing(data)

    def _station_hotels(self, county: counties.County) -> dict:
        name = counties.MAIN_STATIONS[county.slug]
        found = places.text_search(self.maps, f"{county.name} {name}", fields=places.LOOKUP_FIELDS,
                                   restriction=counties.location_restriction(county), page_size=1)
        hits = [places.parse_place(p) for p in found.get("places") or []]
        if not hits or not hits[0]["location"]:
            return {"label": name, "hotels": []}
        center = (hits[0]["location"]["lat"], hits[0]["location"]["lng"])
        return {"label": name, "hotels": stay.rank(self._hotels_near(center), center)}

    # -- 輸出 -----------------------------------------------------------

    def _leg_json(self, leg: Leg) -> dict:
        fastest = leg.fastest
        out = {
            "index": leg.index,
            "from": leg.src.label,
            "to": leg.dst.label,
            "earliestDepart": clock.hhmm(leg.earliest),
            "deadline": clock.hhmm(leg.deadline),
            "windowMin": clock.floor_minutes(leg.deadline - leg.earliest) if leg.deadline else None,
            "fastest": fastest.mode if fastest else None,
            "feasible": None,
            "options": [
                legs_mod.option_json(
                    o, deadline=leg.deadline, is_fastest=o is fastest,
                    maps_url=modes.maps_url(o.mode, leg.src.point, leg.dst.point),
                )
                for o in leg.options
            ],
            "polyline": (fastest.polyline if fastest and fastest.polyline
                         else ((leg.drive or {}).get("polyline") or {}).get("encodedPolyline") or ""),
            "food": leg.food,
            "gapFood": leg.gap_food,
        }
        if fastest and leg.deadline:
            out["feasible"] = legs_mod.slack_min(fastest, leg.deadline) >= 0
        return out


# ---------------------------------------------------------------- 小工具

def _road(mode: str, outcome, earliest: datetime) -> legs_mod.Option:
    if isinstance(outcome, ApiError):
        return legs_mod.unavailable(mode, outcome.message)
    if outcome is None:
        return legs_mod.unavailable(mode, "這次沒有查這一種。")
    return legs_mod.road(mode, outcome[0] if outcome else None, earliest)


def _transit_best(leg: Leg) -> tuple[dict, str]:
    found: list[dict] = []
    errors: list[str] = []
    for name in _TRANSIT_JOBS:
        outcome = leg.results.get(name)
        if isinstance(outcome, ApiError):
            errors.append(outcome.message)
        elif outcome:
            found.extend(outcome)
    best = transit.best_by_category(found, leg.earliest)
    return best, (errors[0] if errors and not found else "")


def _merge(current: list[dict], extra: list[dict]) -> list[dict]:
    """「美食」「小吃」兩次搜尋的結果合在一起，仍然只留前 PER_LEG 家（排序同 food.score）。"""
    seen = {p["placeId"] for p in current}
    merged = current + [p for p in extra if p["placeId"] not in seen]
    merged.sort(key=lambda p: (-food.score(p), p["placeId"]))
    return merged[:food.PER_LEG]


def _county_at(location: geo.LatLng, preferred: str) -> str | None:
    """沒寫縣市的地址，用座標落在哪個縣市的範圍框推斷。框會重疊，優先選行程的縣市。"""
    preferred_county = counties.get(preferred)
    if preferred_county and geo.inside(location, preferred_county.bbox):
        return preferred
    for county in counties.COUNTIES:
        if geo.inside(location, county.bbox):
            return county.slug
    return None


def _stop_json(stop: Stop) -> dict:
    params = {"api": "1", "query": stop.point["query"]}
    if stop.point.get("placeId"):
        params["query_place_id"] = stop.point["placeId"]
    return {
        "kind": stop.kind,
        "label": stop.label,
        "query": stop.point["query"],
        "placeId": stop.point.get("placeId"),
        "county": stop.county,
        "start": clock.hhmm(stop.start),
        "end": clock.hhmm(stop.end),
        "durationMin": stop.duration_min,
        "roomId": stop.room_id,
        "location": geo.as_json(stop.location),
        "mapsUrl": "https://www.google.com/maps/search/?" + urlencode(params),
    }


def plan(trip: dict, rooms: dict[int, dict], *, maps, meter, now: datetime) -> dict:
    return Planner(maps, meter, now).plan(trip, rooms)
