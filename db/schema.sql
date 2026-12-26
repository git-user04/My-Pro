-- TextSwap schema (MySQL 8 / MariaDB 10.5+, InnoDB, utf8mb4)
-- Deviation from the PRD: `condition` is a reserved word in MySQL, so the column is `book_condition`.

CREATE TABLE users (
  id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(100) NOT NULL,
  email VARCHAR(255) NOT NULL,
  password_hash VARCHAR(100) NOT NULL,
  role ENUM('student','admin') NOT NULL DEFAULT 'student',
  city VARCHAR(100) NOT NULL,
  contact_phone VARCHAR(20) NULL,
  email_verified TINYINT(1) NOT NULL DEFAULT 0,
  status ENUM('active','suspended','deleted') NOT NULL DEFAULT 'active',
  rating_avg DECIMAL(3,2) NOT NULL DEFAULT 0,
  rating_count INT UNSIGNED NOT NULL DEFAULT 0,
  failed_logins INT UNSIGNED NOT NULL DEFAULT 0,
  locked_until DATETIME NULL,
  terms_accepted_at DATETIME NOT NULL,
  notify_email TINYINT(1) NOT NULL DEFAULT 1,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  UNIQUE KEY uq_users_email (email)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE auth_tokens (
  id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  user_id INT UNSIGNED NOT NULL,
  purpose ENUM('verify_email','reset_password') NOT NULL,
  token_hash CHAR(64) NOT NULL,
  expires_at DATETIME NOT NULL,
  used_at DATETIME NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_auth_tokens_hash (token_hash),
  KEY idx_auth_tokens_user (user_id, purpose),
  CONSTRAINT fk_auth_tokens_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE institutions (
  id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(255) NOT NULL,
  name_norm VARCHAR(255) NOT NULL,
  city VARCHAR(100) NULL,
  country VARCHAR(100) NOT NULL DEFAULT 'India',
  created_by INT UNSIGNED NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_institutions_norm (name_norm),
  CONSTRAINT fk_institutions_user FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE courses (
  id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  institution_id INT UNSIGNED NOT NULL,
  course_code VARCHAR(30) NOT NULL,
  course_title VARCHAR(255) NOT NULL,
  created_by INT UNSIGNED NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_courses_inst_code (institution_id, course_code),
  CONSTRAINT fk_courses_inst FOREIGN KEY (institution_id) REFERENCES institutions(id),
  CONSTRAINT fk_courses_user FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE books (
  id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  isbn13 CHAR(13) NULL,
  title VARCHAR(300) NOT NULL,
  author VARCHAR(300) NOT NULL,
  edition VARCHAR(50) NULL,
  publisher VARCHAR(200) NULL,
  publish_year SMALLINT UNSIGNED NULL,
  title_norm VARCHAR(300) NOT NULL,
  created_by INT UNSIGNED NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_books_isbn (isbn13),
  KEY idx_books_title_norm (title_norm(100)),
  FULLTEXT KEY ft_books_title_author (title, author),
  CONSTRAINT fk_books_user FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE course_books (
  id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  course_id INT UNSIGNED NOT NULL,
  book_id INT UNSIGNED NOT NULL,
  requirement ENUM('required','recommended') NOT NULL,
  status ENUM('pending','verified','removed') NOT NULL DEFAULT 'pending',
  confirm_count INT UNSIGNED NOT NULL DEFAULT 0,
  added_by INT UNSIGNED NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_course_books (course_id, book_id),
  KEY idx_course_books_status (course_id, status),
  CONSTRAINT fk_cb_course FOREIGN KEY (course_id) REFERENCES courses(id),
  CONSTRAINT fk_cb_book FOREIGN KEY (book_id) REFERENCES books(id),
  CONSTRAINT fk_cb_user FOREIGN KEY (added_by) REFERENCES users(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE course_book_confirmations (
  id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  course_book_id INT UNSIGNED NOT NULL,
  user_id INT UNSIGNED NOT NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_cb_confirm (course_book_id, user_id),
  CONSTRAINT fk_cbc_cb FOREIGN KEY (course_book_id) REFERENCES course_books(id) ON DELETE CASCADE,
  CONSTRAINT fk_cbc_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE user_courses (
  id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  user_id INT UNSIGNED NOT NULL,
  course_id INT UNSIGNED NOT NULL,
  term_season VARCHAR(20) NOT NULL,
  term_year SMALLINT UNSIGNED NOT NULL,
  UNIQUE KEY uq_user_courses (user_id, course_id, term_season, term_year),
  CONSTRAINT fk_uc_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
  CONSTRAINT fk_uc_course FOREIGN KEY (course_id) REFERENCES courses(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE listings (
  id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  seller_id INT UNSIGNED NOT NULL,
  book_id INT UNSIGNED NOT NULL,
  course_id INT UNSIGNED NULL,
  term_season VARCHAR(20) NULL,
  term_year SMALLINT UNSIGNED NULL,
  price DECIMAL(10,2) NOT NULL,
  currency CHAR(3) NOT NULL DEFAULT 'INR',
  book_condition ENUM('new','like_new','good','fair','poor') NOT NULL,
  description TEXT NULL,
  meetup_area VARCHAR(150) NOT NULL,
  status ENUM('active','reserved','sold','withdrawn','removed') NOT NULL DEFAULT 'active',
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  expires_at DATETIME NOT NULL,
  KEY idx_listings_book_status (book_id, status),
  KEY idx_listings_course_status (course_id, status),
  KEY idx_listings_seller (seller_id, status),
  KEY idx_listings_status_created (status, created_at),
  CONSTRAINT chk_listings_price CHECK (price >= 0),
  CONSTRAINT fk_listings_seller FOREIGN KEY (seller_id) REFERENCES users(id),
  CONSTRAINT fk_listings_book FOREIGN KEY (book_id) REFERENCES books(id),
  CONSTRAINT fk_listings_course FOREIGN KEY (course_id) REFERENCES courses(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE listing_photos (
  id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  listing_id INT UNSIGNED NOT NULL,
  file_path VARCHAR(255) NOT NULL,
  position TINYINT UNSIGNED NOT NULL DEFAULT 0,
  CONSTRAINT fk_photos_listing FOREIGN KEY (listing_id) REFERENCES listings(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE wanted_posts (
  id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  buyer_id INT UNSIGNED NOT NULL,
  book_id INT UNSIGNED NULL,
  course_id INT UNSIGNED NULL,
  max_price DECIMAL(10,2) NOT NULL,
  active TINYINT(1) NOT NULL DEFAULT 1,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  KEY idx_wanted_book (book_id, active),
  KEY idx_wanted_course (course_id, active),
  CONSTRAINT chk_wanted_target CHECK (book_id IS NOT NULL OR course_id IS NOT NULL),
  CONSTRAINT fk_wanted_buyer FOREIGN KEY (buyer_id) REFERENCES users(id) ON DELETE CASCADE,
  CONSTRAINT fk_wanted_book FOREIGN KEY (book_id) REFERENCES books(id),
  CONSTRAINT fk_wanted_course FOREIGN KEY (course_id) REFERENCES courses(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 'queued' is added to the PRD's status list to support the "queue pending requests on accept" option.
-- active_buyer is NULL for finished states, so the unique key allows only ONE live request per buyer per listing.
CREATE TABLE exchange_requests (
  id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  listing_id INT UNSIGNED NOT NULL,
  buyer_id INT UNSIGNED NOT NULL,
  message VARCHAR(500) NULL,
  offered_price DECIMAL(10,2) NULL,
  buyer_share ENUM('email','phone') NOT NULL DEFAULT 'email',   -- contact detail the buyer agrees to reveal
  seller_share ENUM('email','phone') NULL,                      -- chosen by the seller on acceptance
  status ENUM('pending','queued','accepted','declined','cancelled','expired','completed') NOT NULL DEFAULT 'pending',
  active_buyer INT UNSIGNED GENERATED ALWAYS AS (
    CASE WHEN status IN ('pending','queued','accepted') THEN buyer_id ELSE NULL END
  ) STORED,
  -- Database-level guarantee: at most ONE accepted request per listing, even if application locking were bypassed.
  accepted_key TINYINT GENERATED ALWAYS AS (CASE WHEN status = 'accepted' THEN 1 ELSE NULL END) STORED,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  responded_at DATETIME NULL,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  UNIQUE KEY uq_requests_active (listing_id, active_buyer),
  UNIQUE KEY uq_requests_one_accepted (listing_id, accepted_key),
  KEY idx_requests_buyer (buyer_id, status),
  KEY idx_requests_status_created (status, created_at),
  CONSTRAINT fk_requests_listing FOREIGN KEY (listing_id) REFERENCES listings(id),
  CONSTRAINT fk_requests_buyer FOREIGN KEY (buyer_id) REFERENCES users(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE meetups (
  id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  request_id INT UNSIGNED NOT NULL,
  place VARCHAR(200) NOT NULL,
  scheduled_at DATETIME NOT NULL,
  proposed_by INT UNSIGNED NOT NULL,
  status ENUM('proposed','confirmed','cancelled') NOT NULL DEFAULT 'proposed',
  UNIQUE KEY uq_meetups_request (request_id),
  CONSTRAINT fk_meetups_request FOREIGN KEY (request_id) REFERENCES exchange_requests(id),
  CONSTRAINT fk_meetups_user FOREIGN KEY (proposed_by) REFERENCES users(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE ratings (
  id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  request_id INT UNSIGNED NOT NULL,
  rater_id INT UNSIGNED NOT NULL,
  ratee_id INT UNSIGNED NOT NULL,
  score TINYINT UNSIGNED NOT NULL,
  comment VARCHAR(300) NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_ratings (request_id, rater_id),
  CONSTRAINT chk_ratings_score CHECK (score BETWEEN 1 AND 5),
  CONSTRAINT fk_ratings_request FOREIGN KEY (request_id) REFERENCES exchange_requests(id),
  CONSTRAINT fk_ratings_rater FOREIGN KEY (rater_id) REFERENCES users(id),
  CONSTRAINT fk_ratings_ratee FOREIGN KEY (ratee_id) REFERENCES users(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE notifications (
  id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  user_id INT UNSIGNED NOT NULL,
  type VARCHAR(50) NOT NULL,
  payload TEXT NOT NULL,
  ref VARCHAR(80) NULL,  -- dedupe key for reminders sent by scheduled jobs
  is_read TINYINT(1) NOT NULL DEFAULT 0,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  KEY idx_notifications_user (user_id, is_read, created_at),
  KEY idx_notifications_ref (user_id, type, ref),
  CONSTRAINT fk_notifications_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE reports (
  id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  reporter_id INT UNSIGNED NOT NULL,
  target_type ENUM('listing','user','course_book') NOT NULL,
  target_id INT UNSIGNED NOT NULL,
  reason VARCHAR(500) NOT NULL,
  status ENUM('open','resolved','dismissed') NOT NULL DEFAULT 'open',
  resolved_by INT UNSIGNED NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  KEY idx_reports_status (status, created_at),
  CONSTRAINT fk_reports_reporter FOREIGN KEY (reporter_id) REFERENCES users(id),
  CONSTRAINT fk_reports_resolver FOREIGN KEY (resolved_by) REFERENCES users(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE audit_log (
  id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  actor_id INT UNSIGNED NULL,
  action VARCHAR(80) NOT NULL,
  target_type VARCHAR(40) NULL,
  target_id INT UNSIGNED NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  KEY idx_audit_created (created_at),
  CONSTRAINT fk_audit_actor FOREIGN KEY (actor_id) REFERENCES users(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
