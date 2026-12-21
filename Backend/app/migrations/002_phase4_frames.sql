PRAGMA foreign_keys = ON;
BEGIN IMMEDIATE;

CREATE TABLE IF NOT EXISTS frame_truth (
    run_id INTEGER NOT NULL,
    camera_id TEXT NOT NULL,
    t REAL NOT NULL,
    lighting TEXT NOT NULL CHECK (lighting IN ('day', 'artificial', 'dark')),
    person_id TEXT NOT NULL,
    bbox TEXT NOT NULL,
    activity TEXT,
    distance_m REAL NOT NULL CHECK (distance_m >= 0),
    occlusion_ratio REAL NOT NULL CHECK (occlusion_ratio >= 0 AND occlusion_ratio <= 1),
    visible INTEGER NOT NULL CHECK (visible IN (0, 1)),
    PRIMARY KEY (run_id, camera_id, t, lighting, person_id),
    FOREIGN KEY (run_id, camera_id, t, lighting)
        REFERENCES frame(run_id, camera_id, t, lighting) ON DELETE CASCADE,
    FOREIGN KEY (run_id, person_id)
        REFERENCES person(run_id, person_id)
);

CREATE TABLE IF NOT EXISTS frame_variant (
    run_id INTEGER NOT NULL,
    camera_id TEXT NOT NULL,
    t REAL NOT NULL,
    lighting TEXT NOT NULL CHECK (lighting IN ('day', 'artificial', 'dark')),
    render_mode TEXT NOT NULL CHECK (render_mode = 'cctv-look'),
    image_path TEXT NOT NULL,
    PRIMARY KEY (run_id, camera_id, t, lighting, render_mode),
    FOREIGN KEY (run_id, camera_id, t, lighting)
        REFERENCES frame(run_id, camera_id, t, lighting) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS ix_frame_truth_person_time
    ON frame_truth(run_id, person_id, t);
CREATE INDEX IF NOT EXISTS ix_frame_truth_camera_time
    ON frame_truth(run_id, camera_id, t, lighting, visible);
CREATE INDEX IF NOT EXISTS ix_frame_variant_camera_time
    ON frame_variant(run_id, camera_id, t, lighting, render_mode);
CREATE INDEX IF NOT EXISTS ix_person_state_person_time
    ON person_state(run_id, person_id, t);

INSERT OR IGNORE INTO schema_version(version, applied_at, run_id)
VALUES (2, CURRENT_TIMESTAMP, NULL);
COMMIT;
