# LibraryPro — College Library Management System

LibraryPro is a complete, local-first Windows desktop Library Management System built for college librarians and library administrators using Python 3, CustomTkinter, SQLAlchemy, and local MySQL 8.0 (`librarypro_db`).

## Key Features

- **Local-Only Architecture**: All records live in your local MySQL Server (`127.0.0.1:3306`, `librarypro_db`). Normal library operations work completely offline without internet access. No student login or student portal exists.
- **Secure First-Run Setup & Role-Based Login**: DPAPI-encrypted local MySQL credentials, PBKDF2-SHA256 salted password hashing (600,000 iterations), Administrator/Librarian/Assistant Librarian roles, configurable permissions, login activity logs, and full audit logging.
- **Course & Department Management**: Independent course collections (`PUC`, `BBA`, `BCA`, `MCA`, `MBA`, `Faculty`, or custom) with per-course borrowing quotas, loan periods, renewal limits, and daily fine rates.
- **Configurable Cross-Course Book Access Policies**: `All Courses`, `Selected Courses`, `Own Course Only`, and `Reference Only`.
- **Title vs. Physical Copy Separation**: Each physical book copy has its own unique Accession Number and Barcode.
- **USB Barcode Scanning & Code 128 Label Printing**: Keyboard-wedge USB scanner support across Student Registration, Book Catalogue, Issue, Return, Renew, Stock Verification, and multi-label A4 PDF printing + Student Library ID Cards.
- **Circulation & Fine Management**: Atomic transactions for Issue, Return, Renewal, Reservation waiting lists, automatic overdue calculation, partial/full fine payments, and PDF receipts.
- **Student-Wise, Course-Wise & Central Reports**: Calculated live from actual database transactions with PDF (ReportLab) and Excel (OpenPyXL) export and print support.
- **Email Center**: Queue-based SMTP notifications (individual, course, selected, broadcast) with accurate `Queued`, `Sent_Accepted`, `Delivered`, `Bounced`, and `Failed` tracking and retry handling.
- **Acquisitions, Inventory & Safe Backup/Restore**: Supplier/invoice tracking, barcode stock verification, SHA-256 verified `mysqldump` backups, scheduled auto-backup, and pre-restore safety snapshots.

---

## 1. Prerequisites (Windows 10 / 11)

1. **Python 3.10+** (tested on Python 3.15.2)
2. **MySQL Server 8.0** running locally on `127.0.0.1:3306` (`MySQL80` Windows service)
3. **MySQL Workbench 8.0** (optional, for visual database administration)

---

## 2. Installation

```powershell
cd C:\LibraryPro
python -m pip install -r requirements.txt
```

---

## 3. Running LibraryPro & First-Run Setup

```powershell
cd C:\LibraryPro
python main.py
```

On first launch:
1. **Local MySQL Setup**: Enter `127.0.0.1`, port `3306`, database `librarypro_db`, and your local MySQL username/password. Click **Test Connection**, then **Save & Initialize Database**. LibraryPro will automatically create `librarypro_db`, all relational tables, indexes, foreign keys, and default courses/categories/policies. Credentials are encrypted per-user using Windows DPAPI (`%LOCALAPPDATA%\LibraryPro\db_config.json`).
2. **Create Initial Administrator**: Enter your Administrator username, full name, and strong password (min 8 characters with letters and digits).
3. Sign in with your newly created Administrator account.

---

## 4. Opening `librarypro_db` in MySQL Workbench

1. Open **MySQL Workbench**.
2. Click the `+` icon next to **MySQL Connections** (or open your existing `Local instance MySQL80`).
3. Ensure **Hostname** is `127.0.0.1`, **Port** is `3306`, and **Username** is your local MySQL user.
4. Double-click the connection, then in the left **Schemas** panel expand **`librarypro_db`** -> **Tables** to inspect all 30+ tables (`students`, `book_titles`, `book_copies`, `issue_transactions`, `return_transactions`, `fine_transactions`, `payments`, `courses`, etc.).
5. A standalone SQL DDL reference is also available at `database/schema.sql`.

---

## 5. Testing

Run the automated integration & UI smoke test suite:

```powershell
cd C:\LibraryPro
python -m pytest -v tests
```

To run the test suite directly against your local MySQL instance (using a dedicated test database, never your production `librarypro_db`):

```powershell
$env:LIBRARYPRO_TEST_MYSQL_URI = "mysql+pymysql://<user>:<password>@127.0.0.1:3306/librarypro_test"
python -m pytest -v tests
```

---

## 6. Database Backup & Restore

- **Manual Backup**: Go to **System Settings -> Backup & Database -> Create Manual Backup Now**. Backups are saved with a `.sha256` integrity checksum in your configured backup folder (default: `%LOCALAPPDATA%\LibraryPro\backups`).
- **Automatic Backup**: Enabled by default every 24 hours while LibraryPro is running.
- **Safe Restore**: Select a backup in **System Settings -> Backup & Database**, click **Verify Selected Backup**, then **Safe Restore Selected**. LibraryPro automatically creates a `pre_restore_safety` snapshot before restoring.

---

## 7. Packaging as a Windows `.exe` (PyInstaller)

```powershell
cd C:\LibraryPro
pyinstaller LibraryPro.spec --noconfirm
```

The standalone Windows build will be generated in `C:\LibraryPro\dist\LibraryPro\LibraryPro.exe`.
