-- 初始化建表（SQLite）
-- 與 novellib/model 下各 *_tab.py 一一對應；改 model 必同步改此檔。
-- created_at / updated_at 由 SQL 端給預設值，updated_at 由寫入端自行更新。

-- ---------------------------------------------------------------- shelf

CREATE TABLE IF NOT EXISTS book_tab (
    id               INTEGER       NOT NULL PRIMARY KEY AUTOINCREMENT,
    source           VARCHAR(16)   NOT NULL,
    source_book_id   VARCHAR(64)   NOT NULL,
    folder_name      VARCHAR(128)  NOT NULL,
    title            VARCHAR(128)  NOT NULL,
    author           VARCHAR(64)   NOT NULL DEFAULT '',
    cover_path       VARCHAR(255)  NOT NULL DEFAULT '',
    update_mode      VARCHAR(8)    NOT NULL DEFAULT 'auto',
    fetched_count    INTEGER       NOT NULL DEFAULT 0,
    last_checked_at  DATETIME,
    last_changed_at  DATETIME,
    next_check_at    DATETIME,
    failure_count    INTEGER       NOT NULL DEFAULT 0,
    version          INTEGER       NOT NULL DEFAULT 0,
    created_at       DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at       DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT book_tab_source_book_uniq UNIQUE (source, source_book_id),
    CONSTRAINT book_tab_source_folder_uniq UNIQUE (source, folder_name)
);
CREATE INDEX IF NOT EXISTS book_tab_source_idx ON book_tab (source);
CREATE INDEX IF NOT EXISTS book_tab_last_changed_at_idx ON book_tab (last_changed_at);
CREATE INDEX IF NOT EXISTS book_tab_next_check_at_idx ON book_tab (next_check_at);

CREATE TABLE IF NOT EXISTS volume_tab (
    id               INTEGER       NOT NULL PRIMARY KEY AUTOINCREMENT,
    book_id          INTEGER       NOT NULL REFERENCES book_tab (id) ON DELETE CASCADE,
    path             VARCHAR(255)  NOT NULL UNIQUE,
    title            VARCHAR(160)  NOT NULL,
    size_bytes       INTEGER       NOT NULL,
    content_version  VARCHAR(16)   NOT NULL,
    first_chapter    INTEGER,
    last_chapter     INTEGER,
    sealed           BOOL          NOT NULL DEFAULT 0,
    display_order    INTEGER       NOT NULL DEFAULT 0,
    created_at       DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at       DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS volume_tab_book_id_idx ON volume_tab (book_id);
CREATE INDEX IF NOT EXISTS volume_tab_display_order_idx ON volume_tab (display_order);

-- ---------------------------------------------------------------- device

CREATE TABLE IF NOT EXISTS device_tab (
    id            INTEGER      NOT NULL PRIMARY KEY AUTOINCREMENT,
    device_code   VARCHAR(64)  NOT NULL UNIQUE,
    library_code  VARCHAR(32)  NOT NULL DEFAULT 'default',
    reading_code  VARCHAR(32)  NOT NULL DEFAULT 'default',
    last_sync_at  DATETIME,
    reading_log_id      VARCHAR(16)  NOT NULL DEFAULT '',
    reading_log_offset  INTEGER      NOT NULL DEFAULT 0,
    note          TEXT         NOT NULL DEFAULT '',
    created_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS device_tab_library_code_idx ON device_tab (library_code);
CREATE INDEX IF NOT EXISTS device_tab_reading_code_idx ON device_tab (reading_code);

CREATE TABLE IF NOT EXISTS library_book_tab (
    id            INTEGER      NOT NULL PRIMARY KEY AUTOINCREMENT,
    library_code  VARCHAR(32)  NOT NULL,
    book_id       INTEGER      NOT NULL REFERENCES book_tab (id) ON DELETE CASCADE,
    created_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT library_book_tab_library_book_uniq UNIQUE (library_code, book_id)
);
CREATE INDEX IF NOT EXISTS library_book_tab_library_code_idx ON library_book_tab (library_code);
CREATE INDEX IF NOT EXISTS library_book_tab_book_id_idx ON library_book_tab (book_id);

CREATE TABLE IF NOT EXISTS progress_tab (
    id            INTEGER       NOT NULL PRIMARY KEY AUTOINCREMENT,
    reading_code  VARCHAR(32)   NOT NULL,
    volume_path   VARCHAR(255)  NOT NULL,
    spine_index   INTEGER       NOT NULL,
    page_index    INTEGER       NOT NULL,
    page_total    INTEGER       NOT NULL DEFAULT 0,
    text_offset   INTEGER,
    device_code   VARCHAR(64)   NOT NULL,
    reported_at   DATETIME      NOT NULL,
    created_at    DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at    DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT progress_tab_reading_volume_uniq UNIQUE (reading_code, volume_path)
);
CREATE INDEX IF NOT EXISTS progress_tab_reading_code_idx ON progress_tab (reading_code);
CREATE INDEX IF NOT EXISTS progress_tab_volume_path_idx ON progress_tab (volume_path);

CREATE TABLE IF NOT EXISTS user_tab (
    id            INTEGER      NOT NULL PRIMARY KEY AUTOINCREMENT,
    name          VARCHAR(64)  NOT NULL,
    link_code     VARCHAR(48)  NOT NULL UNIQUE,
    reading_code  VARCHAR(32)  NOT NULL UNIQUE,
    enabled       BOOL         NOT NULL DEFAULT 1,
    last_seen_at  DATETIME,
    last_activity_at  DATETIME,
    reading_limit        TEXT  NOT NULL DEFAULT '{}' CHECK (json_valid(reading_limit)),
    reading_limit_state  TEXT  NOT NULL DEFAULT '{}' CHECK (json_valid(reading_limit_state)),
    created_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS reading_time_tab (
    id            INTEGER      NOT NULL PRIMARY KEY AUTOINCREMENT,
    reading_code  VARCHAR(32)  NOT NULL,
    bucket_start  DATETIME     NOT NULL,
    book_id       INTEGER      NOT NULL DEFAULT 0,
    seconds       INTEGER      NOT NULL DEFAULT 0,
    created_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT reading_time_tab_reading_bucket_book_uniq UNIQUE (reading_code, bucket_start, book_id)
);
CREATE INDEX IF NOT EXISTS reading_time_tab_reading_code_idx ON reading_time_tab (reading_code);
CREATE INDEX IF NOT EXISTS reading_time_tab_bucket_start_idx ON reading_time_tab (bucket_start);

CREATE TABLE IF NOT EXISTS user_hidden_book_tab (
    id          INTEGER   NOT NULL PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER   NOT NULL REFERENCES user_tab (id) ON DELETE CASCADE,
    book_id     INTEGER   NOT NULL REFERENCES book_tab (id) ON DELETE CASCADE,
    created_at  DATETIME  NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at  DATETIME  NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT user_hidden_book_tab_user_book_uniq UNIQUE (user_id, book_id)
);
CREATE INDEX IF NOT EXISTS user_hidden_book_tab_user_id_idx ON user_hidden_book_tab (user_id);
CREATE INDEX IF NOT EXISTS user_hidden_book_tab_book_id_idx ON user_hidden_book_tab (book_id);

CREATE TABLE IF NOT EXISTS bookmark_tab (
    id            INTEGER       NOT NULL PRIMARY KEY AUTOINCREMENT,
    reading_code  VARCHAR(32)   NOT NULL,
    volume_path   VARCHAR(255)  NOT NULL,
    spine_index   INTEGER       NOT NULL,
    page_index    INTEGER       NOT NULL,
    page_total    INTEGER       NOT NULL DEFAULT 0,
    excerpt       VARCHAR(120)  NOT NULL DEFAULT '',
    created_at    DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at    DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS bookmark_tab_reading_code_idx ON bookmark_tab (reading_code);
CREATE INDEX IF NOT EXISTS bookmark_tab_volume_path_idx ON bookmark_tab (volume_path);

-- ---------------------------------------------------------------- system

CREATE TABLE IF NOT EXISTS job_run_tab (
    id             INTEGER      NOT NULL PRIMARY KEY AUTOINCREMENT,
    job_name       VARCHAR(64)  NOT NULL,
    source         VARCHAR(32)  NOT NULL,
    target_date    DATE,
    trigger        VARCHAR(8)   NOT NULL DEFAULT 'cron',
    started_at     DATETIME     NOT NULL,
    finished_at    DATETIME,
    status         VARCHAR(8)   NOT NULL,
    rows_written   INTEGER      NOT NULL DEFAULT 0,
    error_message  TEXT         NOT NULL DEFAULT '',
    note           TEXT         NOT NULL DEFAULT '',
    created_at     DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at     DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS job_run_tab_job_name_idx ON job_run_tab (job_name);
CREATE INDEX IF NOT EXISTS job_run_tab_source_idx ON job_run_tab (source);
CREATE INDEX IF NOT EXISTS job_run_tab_started_at_idx ON job_run_tab (started_at);

CREATE TABLE IF NOT EXISTS job_queue_tab (
    id             INTEGER       NOT NULL PRIMARY KEY AUTOINCREMENT,
    job_name       VARCHAR(64)   NOT NULL,
    params         TEXT          NOT NULL DEFAULT '{}' CHECK (json_valid(params)),
    params_key     VARCHAR(256)  NOT NULL,
    priority       INTEGER       NOT NULL DEFAULT 10,
    trigger        VARCHAR(8)    NOT NULL DEFAULT 'cron',
    status         VARCHAR(16)   NOT NULL,
    attempts       INTEGER       NOT NULL DEFAULT 0,
    max_attempts   INTEGER       NOT NULL DEFAULT 3,
    next_run_at    DATETIME      NOT NULL,
    enqueued_at    DATETIME      NOT NULL,
    started_at     DATETIME,
    finished_at    DATETIME,
    note           TEXT          NOT NULL DEFAULT '',
    progress_text  TEXT          NOT NULL DEFAULT '',
    error_message  TEXT          NOT NULL DEFAULT '',
    job_run_id     INTEGER       REFERENCES job_run_tab (id) ON DELETE SET NULL,
    created_at     DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at     DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS job_queue_tab_job_name_idx ON job_queue_tab (job_name);
CREATE INDEX IF NOT EXISTS job_queue_tab_params_key_idx ON job_queue_tab (params_key);
CREATE INDEX IF NOT EXISTS job_queue_tab_priority_idx ON job_queue_tab (priority);
CREATE INDEX IF NOT EXISTS job_queue_tab_status_idx ON job_queue_tab (status);
CREATE INDEX IF NOT EXISTS job_queue_tab_next_run_at_idx ON job_queue_tab (next_run_at);
CREATE INDEX IF NOT EXISTS job_queue_tab_job_run_id_idx ON job_queue_tab (job_run_id);

CREATE TABLE IF NOT EXISTS wallpaper_tab (
    id               INTEGER       NOT NULL PRIMARY KEY AUTOINCREMENT,
    file_name        VARCHAR(128)  NOT NULL UNIQUE,
    title            VARCHAR(128)  NOT NULL,
    original_suffix  VARCHAR(8)    NOT NULL,
    fit_mode         VARCHAR(8)    NOT NULL DEFAULT 'crop',
    dithered         BOOL          NOT NULL DEFAULT 1,
    size_bytes       INTEGER       NOT NULL,
    content_version  VARCHAR(16)   NOT NULL,
    placement        INTEGER       NOT NULL DEFAULT 0,
    display_order    INTEGER       NOT NULL DEFAULT 0,
    created_at       DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at       DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS source_request_tab (
    id            INTEGER      NOT NULL PRIMARY KEY AUTOINCREMENT,
    source        VARCHAR(32)  NOT NULL,
    requested_at  DATETIME     NOT NULL,
    created_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS source_request_tab_source_idx ON source_request_tab (source);
CREATE INDEX IF NOT EXISTS source_request_tab_requested_at_idx ON source_request_tab (requested_at);

CREATE TABLE IF NOT EXISTS setting_tab (
    id          INTEGER       NOT NULL PRIMARY KEY AUTOINCREMENT,
    key         VARCHAR(64)   NOT NULL UNIQUE,
    value       VARCHAR(256)  NOT NULL DEFAULT '',
    created_at  DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at  DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP
);
