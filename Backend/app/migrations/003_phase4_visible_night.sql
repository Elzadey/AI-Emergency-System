PRAGMA foreign_keys = ON;
BEGIN IMMEDIATE;

CREATE TABLE frame_truth_v3 (
    run_id INTEGER NOT NULL,
    camera_id TEXT NOT NULL,
    t REAL NOT NULL,
    lighting TEXT NOT NULL CHECK (lighting IN ('day', 'artificial', 'dark', 'night')),
    person_id TEXT NOT NULL,
    bbox TEXT NOT NULL,
    activity TEXT,
    distance_m REAL NOT NULL CHECK (distance_m >= 0),
    occlusion_ratio REAL NOT NULL CHECK (occlusion_ratio >= 0 AND occlusion_ratio <= 1),
    visible INTEGER NOT NULL CHECK (visible IN (0, 1)),
    in_frustum INTEGER NOT NULL DEFAULT 1 CHECK (in_frustum IN (0, 1)),
    visible_ratio REAL NOT NULL DEFAULT 0 CHECK (visible_ratio >= 0 AND visible_ratio <= 1),
    projected_bbox TEXT NOT NULL DEFAULT '[]',
    PRIMARY KEY (run_id, camera_id, t, lighting, person_id),
    FOREIGN KEY (run_id, camera_id, t, lighting)
        REFERENCES frame(run_id, camera_id, t, lighting) ON DELETE CASCADE,
    FOREIGN KEY (run_id, person_id)
        REFERENCES person(run_id, person_id)
);
INSERT INTO frame_truth_v3(run_id,camera_id,t,lighting,person_id,bbox,activity,distance_m,
                           occlusion_ratio,visible,in_frustum,visible_ratio,projected_bbox)
SELECT run_id,camera_id,t,lighting,person_id,bbox,activity,distance_m,occlusion_ratio,visible,
       1,1.0-occlusion_ratio,bbox
FROM frame_truth;
DROP TABLE frame_truth;
ALTER TABLE frame_truth_v3 RENAME TO frame_truth;
CREATE INDEX ix_frame_truth_person_time ON frame_truth(run_id, person_id, t);
CREATE INDEX ix_frame_truth_camera_time ON frame_truth(run_id, camera_id, t, lighting, visible);

CREATE TABLE frame_variant_v3 (
    run_id INTEGER NOT NULL,
    camera_id TEXT NOT NULL,
    t REAL NOT NULL,
    lighting TEXT NOT NULL CHECK (lighting IN ('day', 'artificial', 'dark', 'night')),
    render_mode TEXT NOT NULL CHECK (render_mode IN ('cctv-look', 'dark-reference')),
    image_path TEXT NOT NULL,
    PRIMARY KEY (run_id, camera_id, t, lighting, render_mode),
    FOREIGN KEY (run_id, camera_id, t, lighting)
        REFERENCES frame(run_id, camera_id, t, lighting) ON DELETE CASCADE
);
INSERT INTO frame_variant_v3(run_id,camera_id,t,lighting,render_mode,image_path)
SELECT run_id,camera_id,t,lighting,render_mode,image_path FROM frame_variant;
DROP TABLE frame_variant;
ALTER TABLE frame_variant_v3 RENAME TO frame_variant;
CREATE INDEX ix_frame_variant_camera_time ON frame_variant(run_id,camera_id,t,lighting,render_mode);

INSERT OR IGNORE INTO schema_version(version, applied_at, run_id)
VALUES (3, CURRENT_TIMESTAMP, NULL);
COMMIT;
