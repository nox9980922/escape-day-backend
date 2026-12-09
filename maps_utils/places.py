"""
Places API (New) 的包裝：文字搜尋（含沿路搜尋）、地點詳細資料、評論。

★ 依 Google 的條款，這裡拿到的名稱、地址、評分、評論、座標都只能「當下顯示」，
  不能存進資料庫；唯一能永久保存的是 place_id。所以這個模組只回資料、不碰資料庫。
★ 欄位遮罩決定計費等級（單價見 Google Maps Platform 價目表，每個等級每月都有
  免費額度）：
    只要 id、地址          → Text Search Pro（排程掃描工作室）
    要評分、營業時間       → Text Search Enterprise（工作室清單、美食、住宿）
    要評論                 → Place Details Enterprise + Atmosphere（評論區）
"""

from __future__ import annotations

from plan_utils import clock
from plan_utils.geo import LatLng

SEARCH_URL = "https://places.googleapis.com/v1/places:searchText"
DETAILS_URL = "https://places.googleapis.com/v1/places/{place_id}"
LANGUAGE = "zh-TW"
REGION = "TW"


def _mask(*fields: str) -> str:
    return ",".join(fields)


SCAN_FIELDS = _mask("places.id", "places.formattedAddress", "places.businessStatus", "nextPageToken")
LOOKUP_FIELDS = _mask("places.id", "places.displayName", "places.formattedAddress", "places.location")
_LISTING = ("places.id", "places.displayName", "places.formattedAddress", "places.location",
            "places.rating", "places.userRatingCount", "places.googleMapsUri", "places.businessStatus")
STUDIO_FIELDS = _mask(*_LISTING, "places.websiteUri", "nextPageToken")
NEARBY_FOOD_FIELDS = _mask(*_LISTING, "places.regularOpeningHours", "places.types", "places.primaryType")
FOOD_FIELDS = _mask(NEARBY_FOOD_FIELDS, "routingSummaries")
HOTEL_FIELDS = _mask(*_LISTING, "places.websiteUri", "routingSummaries")
DETAIL_FIELDS = _mask(
    "id", "displayName", "formattedAddress", "location", "rating", "userRatingCount",
    "googleMapsUri", "websiteUri", "regularOpeningHours", "reviews", "businessStatus",
)


def circle(center: LatLng, radius_m: float) -> dict:
    return {"circle": {"center": {"latitude": center[0], "longitude": center[1]}, "radius": float(radius_m)}}


def text_search(client, query: str, *, fields: str, page_size: int = 20, page_token: str | None = None,
                restriction: dict | None = None, bias: dict | None = None, included_type: str | None = None,
                min_rating: float | None = None, along_polyline: str | None = None,
                routing_origin: LatLng | None = None, travel_mode: str = "DRIVE") -> dict:
    body: dict = {"textQuery": query, "languageCode": LANGUAGE, "regionCode": REGION, "pageSize": page_size}
    if page_token:
        body["pageToken"] = page_token
    if restriction:
        body["locationRestriction"] = restriction
    if bias:
        body["locationBias"] = bias
    if included_type:
        body["includedType"] = included_type
    if min_rating is not None:
        body["minRating"] = min_rating
    if along_polyline:
        body["searchAlongRouteParameters"] = {"polyline": {"encodedPolyline": along_polyline}}
    if routing_origin:
        body["routingParameters"] = {
            "origin": {"latitude": routing_origin[0], "longitude": routing_origin[1]},
            "travelMode": travel_mode,
        }
    return client.post(SEARCH_URL, body, fields)


def details(client, place_id: str, fields: str = DETAIL_FIELDS) -> dict:
    return client.get(DETAILS_URL.format(place_id=place_id), {"languageCode": LANGUAGE, "regionCode": REGION}, fields)


def parse_place(raw: dict) -> dict:
    location = raw.get("location") or {}
    opening = raw.get("regularOpeningHours") or {}
    has_location = isinstance(location.get("latitude"), (int, float)) and isinstance(location.get("longitude"), (int, float))
    return {
        "id": raw.get("id") or "",
        "name": (raw.get("displayName") or {}).get("text") or "",
        "address": raw.get("formattedAddress") or "",
        "location": {"lat": location["latitude"], "lng": location["longitude"]} if has_location else None,
        "rating": raw.get("rating"),
        "ratingCount": raw.get("userRatingCount") or 0,
        "mapsUrl": raw.get("googleMapsUri") or "",
        "website": raw.get("websiteUri") or "",
        "status": raw.get("businessStatus") or "",
        "types": raw.get("types") or [],
        "primaryType": raw.get("primaryType") or "",
        "periods": opening.get("periods"),
        "weekdayText": opening.get("weekdayDescriptions") or [],
    }


def with_routing(data: dict) -> list[dict]:
    """搜尋結果配上 routingSummaries（兩個陣列依順序一一對應）。"""
    raw_places = data.get("places") or []
    summaries = data.get("routingSummaries") or []
    out = []
    for i, raw in enumerate(raw_places):
        legs = (summaries[i].get("legs") if i < len(summaries) and summaries[i] else None) or []
        out.append({
            "place": parse_place(raw),
            "legs": [{"seconds": clock.seconds(leg.get("duration")), "meters": leg.get("distanceMeters")} for leg in legs],
        })
    return out


def listing_json(place: dict) -> dict:
    """工作室清單、地點搜尋回給前端的欄位。"""
    return {
        "placeId": place["id"],
        "name": place["name"],
        "address": place["address"],
        "location": place["location"],
        "rating": place["rating"],
        "ratingCount": place["ratingCount"],
        "mapsUrl": place["mapsUrl"],
        "website": place["website"],
        "status": place["status"],
    }


def parse_reviews(raw: dict) -> list[dict]:
    """評論原文照登：有 originalText 用原文，沒有才用 Google 回的（可能是翻譯）。"""
    out = []
    for review in raw.get("reviews") or []:
        original = review.get("originalText") or {}
        shown = review.get("text") or {}
        author = review.get("authorAttribution") or {}
        out.append({
            "text": original.get("text") or shown.get("text") or "",
            "language": original.get("languageCode") or shown.get("languageCode") or "",
            "rating": review.get("rating"),
            "when": review.get("relativePublishTimeDescription") or "",
            "publishTime": review.get("publishTime") or "",
            "author": author.get("displayName") or "Google 使用者",
            "authorUrl": author.get("uri") or "",
            "reviewUrl": review.get("googleMapsUri") or "",
        })
    return out
