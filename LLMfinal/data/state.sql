PRAGMA foreign_keys = ON;
CREATE TABLE trip (
    trip_id TEXT PRIMARY KEY NOT NULL,
    revision INTEGER NOT NULL DEFAULT 0 CHECK(revision >= 0),
    profile TEXT NOT NULL CHECK(json_valid(profile))
) STRICT;
CREATE TABLE catalog_ref (
    item_id TEXT PRIMARY KEY NOT NULL CHECK(item_id GLOB 'IT[0-9][0-9][0-9][0-9]'),
    name TEXT NOT NULL
) STRICT;
-- 카탈로그는 JSON이 원본이다. 여행별 확장 키는 동일 여행 안에서만 참조한다.
CREATE TABLE trip_item (
    trip_id TEXT NOT NULL REFERENCES trip,
    item_key TEXT NOT NULL,
    catalog_id TEXT REFERENCES catalog_ref,
    local_name TEXT,
    normalized_name TEXT,
    origin TEXT NOT NULL CHECK(origin IN ('catalog','user','llm_new')),
    review TEXT NOT NULL CHECK(review IN ('accepted','review','rejected')),
    PRIMARY KEY(trip_id,item_key),
    UNIQUE(trip_id,normalized_name),
    CHECK((origin='catalog' AND catalog_id IS NOT NULL AND item_key=catalog_id AND local_name IS NULL)
       OR (origin<>'catalog' AND catalog_id IS NULL AND length(item_key)=34 AND substr(item_key,1,2)='X-'
           AND substr(item_key,3) NOT GLOB '*[^0-9a-f]*' AND local_name IS NOT NULL AND length(trim(local_name))>0
           AND normalized_name IS NOT NULL AND length(trim(normalized_name))>0))
) STRICT;
CREATE TABLE recommendation (
    trip_id TEXT NOT NULL, item_key TEXT NOT NULL,
    required INTEGER NOT NULL CHECK(required BETWEEN 1 AND 10000),
    priority TEXT NOT NULL CHECK(priority IN ('essential','conditional','optional')),
    active INTEGER NOT NULL CHECK(active IN (0,1)),
    excluded INTEGER NOT NULL CHECK(excluded IN (0,1)),
    details TEXT NOT NULL CHECK(json_valid(details)),
    PRIMARY KEY(trip_id,item_key),
    FOREIGN KEY(trip_id,item_key) REFERENCES trip_item
) STRICT;
CREATE TABLE packing (
    trip_id TEXT NOT NULL, item_key TEXT NOT NULL,
    packed INTEGER NOT NULL CHECK(packed BETWEEN 0 AND 10000),
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY(trip_id,item_key),
    FOREIGN KEY(trip_id,item_key) REFERENCES trip_item
) STRICT;
CREATE VIEW checklist AS
SELECT r.trip_id,r.item_key,r.required,coalesce(p.packed,0) AS packed,
       max(0,r.required-coalesce(p.packed,0)) AS shortage,
       coalesce(p.packed,0)>=r.required AS complete,r.priority,r.active,r.excluded,
       i.origin='user' AS user_added,p.updated_at AS packed_updated_at
FROM recommendation r JOIN trip_item i USING(trip_id,item_key)
LEFT JOIN packing p USING(trip_id,item_key) WHERE i.review='accepted';
