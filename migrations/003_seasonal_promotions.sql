CREATE TABLE seasonal_campaigns (
    id TEXT PRIMARY KEY,
    configuration TEXT NOT NULL
);
CREATE TABLE homepage_promotions (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    configuration TEXT NOT NULL
);
CREATE TABLE seasonal_media (
    id TEXT PRIMARY KEY,
    media_type TEXT NOT NULL,
    image_data TEXT NOT NULL
);
