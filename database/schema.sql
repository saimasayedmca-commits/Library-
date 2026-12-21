-- LibraryPro MySQL 8.0 Schema Creation Script
-- Run in MySQL Workbench or let LibraryPro First-Run Setup execute automatically.
CREATE DATABASE IF NOT EXISTS `librarypro_db` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE `librarypro_db`;

CREATE TABLE academic_years (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	year_label VARCHAR(20) NOT NULL, 
	start_date DATE NOT NULL, 
	end_date DATE NOT NULL, 
	is_current BOOL NOT NULL, 
	is_active BOOL NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (year_label)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE application_settings (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	setting_key VARCHAR(100) NOT NULL, 
	setting_value TEXT NOT NULL, 
	value_type VARCHAR(20) NOT NULL, 
	description VARCHAR(255), 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE UNIQUE INDEX ix_application_settings_setting_key ON application_settings (setting_key);

CREATE TABLE authors (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	name VARCHAR(150) NOT NULL, 
	notes VARCHAR(255), 
	PRIMARY KEY (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE UNIQUE INDEX ix_authors_name ON authors (name);

CREATE TABLE book_access_policies (
	code VARCHAR(32) NOT NULL, 
	name VARCHAR(80) NOT NULL, 
	description VARCHAR(255), 
	PRIMARY KEY (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE categories (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	name VARCHAR(80) NOT NULL, 
	color_hex VARCHAR(16) NOT NULL, 
	description VARCHAR(255), 
	PRIMARY KEY (id), 
	UNIQUE (name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE departments (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	code VARCHAR(24) NOT NULL, 
	name VARCHAR(120) NOT NULL, 
	description VARCHAR(255), 
	is_active BOOL NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (code), 
	UNIQUE (name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE memberships (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	name VARCHAR(64) NOT NULL, 
	max_books_override INTEGER, 
	loan_period_override INTEGER, 
	fine_multiplier NUMERIC(5, 2) NOT NULL, 
	description VARCHAR(255), 
	is_active BOOL NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE notifications (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	notif_type VARCHAR(40) NOT NULL, 
	title VARCHAR(160) NOT NULL, 
	message TEXT NOT NULL, 
	severity VARCHAR(16) NOT NULL, 
	is_read BOOL NOT NULL, 
	entity_type VARCHAR(40), 
	entity_id VARCHAR(64), 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE INDEX ix_notifications_notif_type ON notifications (notif_type);
CREATE INDEX ix_notifications_is_read ON notifications (is_read);
CREATE INDEX ix_notifications_created_at ON notifications (created_at);

CREATE TABLE publishers (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	name VARCHAR(150) NOT NULL, 
	city VARCHAR(100), 
	website VARCHAR(200), 
	PRIMARY KEY (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE UNIQUE INDEX ix_publishers_name ON publishers (name);

CREATE TABLE roles (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	name VARCHAR(50) NOT NULL, 
	description VARCHAR(255), 
	permissions_json TEXT NOT NULL, 
	is_system BOOL NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE schema_migrations (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	version VARCHAR(32) NOT NULL, 
	name VARCHAR(128) NOT NULL, 
	applied_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (version)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE suppliers (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	name VARCHAR(150) NOT NULL, 
	contact_person VARCHAR(120), 
	phone VARCHAR(30), 
	email VARCHAR(120), 
	address TEXT, 
	tax_id VARCHAR(64), 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE courses (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	code VARCHAR(24) NOT NULL, 
	name VARCHAR(120) NOT NULL, 
	department_id INTEGER, 
	duration_years INTEGER NOT NULL, 
	total_semesters INTEGER NOT NULL, 
	max_books_allowed INTEGER NOT NULL, 
	loan_period_days INTEGER NOT NULL, 
	max_renewals INTEGER NOT NULL, 
	fine_per_day NUMERIC(10, 2) NOT NULL, 
	reservation_limit INTEGER NOT NULL, 
	is_active BOOL NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(department_id) REFERENCES departments (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE UNIQUE INDEX ix_courses_code ON courses (code);

CREATE TABLE users (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	username VARCHAR(64) NOT NULL, 
	full_name VARCHAR(120) NOT NULL, 
	email VARCHAR(120), 
	password_hash VARCHAR(255) NOT NULL, 
	role_id INTEGER NOT NULL, 
	is_active BOOL NOT NULL, 
	must_change_password BOOL NOT NULL, 
	last_login_at DATETIME, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(role_id) REFERENCES roles (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE UNIQUE INDEX ix_users_username ON users (username);

CREATE TABLE audit_logs (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	user_id INTEGER, 
	username VARCHAR(64) NOT NULL, 
	action VARCHAR(80) NOT NULL, 
	entity_type VARCHAR(64) NOT NULL, 
	entity_id VARCHAR(64), 
	details_json TEXT, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE INDEX ix_audit_logs_action ON audit_logs (action);
CREATE INDEX ix_audit_logs_created_at ON audit_logs (created_at);
CREATE INDEX ix_audit_logs_entity_type ON audit_logs (entity_type);

CREATE TABLE book_titles (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	isbn VARCHAR(32), 
	title VARCHAR(255) NOT NULL, 
	subtitle VARCHAR(255), 
	author_id INTEGER NOT NULL, 
	co_author VARCHAR(200), 
	publisher_id INTEGER, 
	edition VARCHAR(50), 
	publication_year INTEGER, 
	subject VARCHAR(120), 
	category_id INTEGER NOT NULL, 
	language VARCHAR(50) NOT NULL, 
	course_collection_id INTEGER, 
	access_policy_code VARCHAR(32) NOT NULL, 
	description TEXT, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(author_id) REFERENCES authors (id), 
	FOREIGN KEY(publisher_id) REFERENCES publishers (id) ON DELETE SET NULL, 
	FOREIGN KEY(category_id) REFERENCES categories (id), 
	FOREIGN KEY(course_collection_id) REFERENCES courses (id) ON DELETE SET NULL, 
	FOREIGN KEY(access_policy_code) REFERENCES book_access_policies (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE INDEX ix_book_titles_isbn ON book_titles (isbn);
CREATE INDEX ix_book_titles_title ON book_titles (title);

CREATE TABLE ebooks (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	title VARCHAR(255) NOT NULL, 
	author VARCHAR(150) NOT NULL, 
	isbn VARCHAR(32), 
	category_id INTEGER, 
	course_collection_id INTEGER, 
	access_policy_code VARCHAR(32) NOT NULL, 
	file_path VARCHAR(500) NOT NULL, 
	file_format VARCHAR(16) NOT NULL, 
	file_size_bytes BIGINT NOT NULL, 
	access_count INTEGER NOT NULL, 
	last_accessed_at DATETIME, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(category_id) REFERENCES categories (id) ON DELETE SET NULL, 
	FOREIGN KEY(course_collection_id) REFERENCES courses (id) ON DELETE SET NULL, 
	FOREIGN KEY(access_policy_code) REFERENCES book_access_policies (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE INDEX ix_ebooks_title ON ebooks (title);

CREATE TABLE login_activity (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	user_id INTEGER, 
	username_attempted VARCHAR(64) NOT NULL, 
	success BOOL NOT NULL, 
	machine_name VARCHAR(120), 
	failure_reason VARCHAR(255), 
	logged_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE INDEX ix_login_activity_logged_at ON login_activity (logged_at);
CREATE INDEX ix_login_activity_username_attempted ON login_activity (username_attempted);

CREATE TABLE purchases (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	invoice_number VARCHAR(64) NOT NULL, 
	supplier_id INTEGER NOT NULL, 
	purchase_date DATE NOT NULL, 
	total_amount NUMERIC(12, 2) NOT NULL, 
	notes TEXT, 
	created_by_user_id INTEGER, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (invoice_number), 
	FOREIGN KEY(supplier_id) REFERENCES suppliers (id), 
	FOREIGN KEY(created_by_user_id) REFERENCES users (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE semesters (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	course_id INTEGER NOT NULL, 
	semester_number INTEGER NOT NULL, 
	name VARCHAR(64) NOT NULL, 
	is_active BOOL NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_course_semester UNIQUE (course_id, semester_number), 
	FOREIGN KEY(course_id) REFERENCES courses (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE book_access_policy_courses (
	book_title_id INTEGER NOT NULL, 
	course_id INTEGER NOT NULL, 
	PRIMARY KEY (book_title_id, course_id), 
	FOREIGN KEY(book_title_id) REFERENCES book_titles (id) ON DELETE CASCADE, 
	FOREIGN KEY(course_id) REFERENCES courses (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE book_copies (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	book_title_id INTEGER NOT NULL, 
	accession_number VARCHAR(64) NOT NULL, 
	barcode VARCHAR(64) NOT NULL, 
	shelf_number VARCHAR(32), 
	rack_number VARCHAR(32), 
	price NUMERIC(10, 2) NOT NULL, 
	purchase_date DATE, 
	supplier_id INTEGER, 
	purchase_id INTEGER, 
	book_condition VARCHAR(24) NOT NULL, 
	status VARCHAR(24) NOT NULL, 
	notes TEXT, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(book_title_id) REFERENCES book_titles (id) ON DELETE RESTRICT, 
	FOREIGN KEY(supplier_id) REFERENCES suppliers (id) ON DELETE SET NULL, 
	FOREIGN KEY(purchase_id) REFERENCES purchases (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE INDEX ix_book_copies_title_status ON book_copies (book_title_id, status);
CREATE INDEX ix_book_copies_status ON book_copies (status);
CREATE UNIQUE INDEX ix_book_copies_accession_number ON book_copies (accession_number);
CREATE UNIQUE INDEX ix_book_copies_barcode ON book_copies (barcode);

CREATE TABLE students (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	student_id VARCHAR(40) NOT NULL, 
	roll_number VARCHAR(40) NOT NULL, 
	full_name VARCHAR(120) NOT NULL, 
	course_id INTEGER NOT NULL, 
	department_id INTEGER, 
	semester_id INTEGER, 
	academic_year_id INTEGER, 
	membership_id INTEGER NOT NULL, 
	admission_year INTEGER NOT NULL, 
	email VARCHAR(120), 
	phone VARCHAR(30), 
	address TEXT, 
	photo_path VARCHAR(500), 
	barcode VARCHAR(64) NOT NULL, 
	membership_status VARCHAR(24) NOT NULL, 
	joined_on DATE NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(course_id) REFERENCES courses (id), 
	FOREIGN KEY(department_id) REFERENCES departments (id) ON DELETE SET NULL, 
	FOREIGN KEY(semester_id) REFERENCES semesters (id) ON DELETE SET NULL, 
	FOREIGN KEY(academic_year_id) REFERENCES academic_years (id) ON DELETE SET NULL, 
	FOREIGN KEY(membership_id) REFERENCES memberships (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE INDEX ix_students_membership_status ON students (membership_status);
CREATE UNIQUE INDEX ix_students_barcode ON students (barcode);
CREATE INDEX ix_students_name ON students (full_name);
CREATE UNIQUE INDEX ix_students_roll_number ON students (roll_number);
CREATE UNIQUE INDEX ix_students_student_id ON students (student_id);
CREATE INDEX ix_students_course_sem ON students (course_id, semester_id);
CREATE INDEX ix_students_email ON students (email);

CREATE TABLE ebook_access_logs (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	ebook_id INTEGER NOT NULL, 
	student_id INTEGER, 
	accessed_by_user_id INTEGER, 
	accessed_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(ebook_id) REFERENCES ebooks (id) ON DELETE CASCADE, 
	FOREIGN KEY(student_id) REFERENCES students (id) ON DELETE SET NULL, 
	FOREIGN KEY(accessed_by_user_id) REFERENCES users (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE INDEX ix_ebook_access_logs_accessed_at ON ebook_access_logs (accessed_at);

CREATE TABLE email_queue (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	student_id INTEGER, 
	recipient_email VARCHAR(150) NOT NULL, 
	recipient_name VARCHAR(120), 
	email_type VARCHAR(50) NOT NULL, 
	subject VARCHAR(255) NOT NULL, 
	body_html TEXT, 
	body_text TEXT NOT NULL, 
	status VARCHAR(24) NOT NULL, 
	retry_count INTEGER NOT NULL, 
	last_error TEXT, 
	provider_message_id VARCHAR(200), 
	scheduled_at DATETIME NOT NULL, 
	sent_at DATETIME, 
	created_by_user_id INTEGER, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(student_id) REFERENCES students (id) ON DELETE SET NULL, 
	FOREIGN KEY(created_by_user_id) REFERENCES users (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE INDEX ix_email_queue_status ON email_queue (status);

CREATE TABLE inventory_records (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	audit_name VARCHAR(120) NOT NULL, 
	book_copy_id INTEGER NOT NULL, 
	expected_status VARCHAR(24) NOT NULL, 
	observed_status VARCHAR(24) NOT NULL, 
	verified_by_user_id INTEGER, 
	verified_at DATETIME NOT NULL, 
	notes VARCHAR(255), 
	PRIMARY KEY (id), 
	FOREIGN KEY(book_copy_id) REFERENCES book_copies (id) ON DELETE CASCADE, 
	FOREIGN KEY(verified_by_user_id) REFERENCES users (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE INDEX ix_inventory_records_audit_name ON inventory_records (audit_name);

CREATE TABLE issue_transactions (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	transaction_code VARCHAR(40) NOT NULL, 
	student_id INTEGER NOT NULL, 
	book_copy_id INTEGER NOT NULL, 
	academic_year_id INTEGER, 
	issued_by_user_id INTEGER, 
	issue_date DATE NOT NULL, 
	due_date DATE NOT NULL, 
	return_date DATE, 
	status VARCHAR(24) NOT NULL, 
	renewal_count INTEGER NOT NULL, 
	notes TEXT, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(student_id) REFERENCES students (id) ON DELETE RESTRICT, 
	FOREIGN KEY(book_copy_id) REFERENCES book_copies (id) ON DELETE RESTRICT, 
	FOREIGN KEY(academic_year_id) REFERENCES academic_years (id) ON DELETE SET NULL, 
	FOREIGN KEY(issued_by_user_id) REFERENCES users (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE INDEX ix_issue_transactions_issue_date ON issue_transactions (issue_date);
CREATE INDEX ix_issue_student_status ON issue_transactions (student_id, status);
CREATE INDEX ix_issue_due_date ON issue_transactions (due_date);
CREATE UNIQUE INDEX ix_issue_transactions_transaction_code ON issue_transactions (transaction_code);
CREATE INDEX ix_issue_copy_status ON issue_transactions (book_copy_id, status);
CREATE INDEX ix_issue_transactions_status ON issue_transactions (status);

CREATE TABLE reservations (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	reservation_code VARCHAR(40) NOT NULL, 
	student_id INTEGER NOT NULL, 
	book_title_id INTEGER NOT NULL, 
	book_copy_id INTEGER, 
	reserved_at DATETIME NOT NULL, 
	expires_at DATETIME, 
	notified_at DATETIME, 
	status VARCHAR(24) NOT NULL, 
	priority_order INTEGER NOT NULL, 
	notes VARCHAR(255), 
	created_by_user_id INTEGER, 
	PRIMARY KEY (id), 
	UNIQUE (reservation_code), 
	FOREIGN KEY(student_id) REFERENCES students (id) ON DELETE CASCADE, 
	FOREIGN KEY(book_title_id) REFERENCES book_titles (id) ON DELETE CASCADE, 
	FOREIGN KEY(book_copy_id) REFERENCES book_copies (id) ON DELETE SET NULL, 
	FOREIGN KEY(created_by_user_id) REFERENCES users (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE INDEX ix_reservations_status ON reservations (status);
CREATE INDEX ix_reservation_title_status ON reservations (book_title_id, status);

CREATE TABLE email_history (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	email_queue_id INTEGER, 
	student_id INTEGER, 
	recipient_email VARCHAR(150) NOT NULL, 
	email_type VARCHAR(50) NOT NULL, 
	subject VARCHAR(255) NOT NULL, 
	status VARCHAR(24) NOT NULL, 
	provider_response TEXT, 
	event_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(email_queue_id) REFERENCES email_queue (id) ON DELETE SET NULL, 
	FOREIGN KEY(student_id) REFERENCES students (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE INDEX ix_email_history_event_at ON email_history (event_at);
CREATE INDEX ix_email_history_recipient_email ON email_history (recipient_email);
CREATE INDEX ix_email_history_status ON email_history (status);

CREATE TABLE fine_transactions (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	student_id INTEGER NOT NULL, 
	issue_transaction_id INTEGER, 
	reason VARCHAR(32) NOT NULL, 
	amount NUMERIC(10, 2) NOT NULL, 
	paid_amount NUMERIC(10, 2) NOT NULL, 
	status VARCHAR(24) NOT NULL, 
	assessed_at DATETIME NOT NULL, 
	assessed_by_user_id INTEGER, 
	notes VARCHAR(255), 
	PRIMARY KEY (id), 
	FOREIGN KEY(student_id) REFERENCES students (id) ON DELETE RESTRICT, 
	FOREIGN KEY(issue_transaction_id) REFERENCES issue_transactions (id) ON DELETE SET NULL, 
	FOREIGN KEY(assessed_by_user_id) REFERENCES users (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE INDEX ix_fine_transactions_status ON fine_transactions (status);
CREATE INDEX ix_fine_student_status ON fine_transactions (student_id, status);

CREATE TABLE renewals (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	issue_transaction_id INTEGER NOT NULL, 
	renewed_by_user_id INTEGER, 
	previous_due_date DATE NOT NULL, 
	new_due_date DATE NOT NULL, 
	renewed_at DATETIME NOT NULL, 
	notes VARCHAR(255), 
	PRIMARY KEY (id), 
	FOREIGN KEY(issue_transaction_id) REFERENCES issue_transactions (id) ON DELETE CASCADE, 
	FOREIGN KEY(renewed_by_user_id) REFERENCES users (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE return_transactions (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	issue_transaction_id INTEGER NOT NULL, 
	returned_by_user_id INTEGER, 
	return_date DATE NOT NULL, 
	overdue_days INTEGER NOT NULL, 
	fine_amount NUMERIC(10, 2) NOT NULL, 
	condition_on_return VARCHAR(24) NOT NULL, 
	notes TEXT, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (issue_transaction_id), 
	FOREIGN KEY(issue_transaction_id) REFERENCES issue_transactions (id) ON DELETE RESTRICT, 
	FOREIGN KEY(returned_by_user_id) REFERENCES users (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE INDEX ix_return_transactions_return_date ON return_transactions (return_date);

CREATE TABLE payments (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	receipt_number VARCHAR(40) NOT NULL, 
	fine_transaction_id INTEGER NOT NULL, 
	student_id INTEGER NOT NULL, 
	amount_paid NUMERIC(10, 2) NOT NULL, 
	payment_method VARCHAR(32) NOT NULL, 
	reference_no VARCHAR(64), 
	paid_at DATETIME NOT NULL, 
	collected_by_user_id INTEGER, 
	notes VARCHAR(255), 
	PRIMARY KEY (id), 
	FOREIGN KEY(fine_transaction_id) REFERENCES fine_transactions (id) ON DELETE RESTRICT, 
	FOREIGN KEY(student_id) REFERENCES students (id) ON DELETE RESTRICT, 
	FOREIGN KEY(collected_by_user_id) REFERENCES users (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE INDEX ix_payments_paid_at ON payments (paid_at);
CREATE UNIQUE INDEX ix_payments_receipt_number ON payments (receipt_number);
