"""Tests for Book Catalogue, Title vs Physical Copy separation, and Barcode Uniqueness (TEST 2, TEST 14)."""
from __future__ import annotations

import pytest
from sqlalchemy import select

from database.connection import session_scope
from database.models import Category, Course
from services.book_service import (
    add_copies_to_title,
    create_book_title_with_copies,
    delete_book_title,
    lookup_copy_by_barcode,
    search_books,
)


def test_puc_book_all_courses_and_duplicate_barcode_rejection(isolated_env):
    """TEST 2 & TEST 14: Add PUC collection book with All Courses policy and test copy separation."""
    admin = isolated_env["admin"]
    with session_scope() as s:
        puc_id = s.scalar(select(Course.id).where(Course.code == "PUC"))
        cat_id = s.scalar(select(Category.id).limit(1))

    bt, copies = create_book_title_with_copies(
        admin,
        title="Fundamentals of Physics",
        author_name="Halliday & Resnick",
        category_id=cat_id,
        isbn="978-0470469088",
        course_collection_id=puc_id,
        access_policy_code="ALL_COURSES",
        num_copies=1,
        explicit_barcode="BK-PUC-001",
        shelf_number="S1",
        rack_number="R2",
        price="550.00",
    )
    assert bt.course_collection.code == "PUC"
    assert bt.access_policy_code == "ALL_COURSES"
    assert len(copies) == 1
    assert copies[0].barcode == "BK-PUC-001"

    # Add 2 more physical copies under the same title
    more = add_copies_to_title(admin, bt.id, count=2, shelf_number="S1")
    assert len(more) == 2
    assert len({c.barcode for c in [copies[0], *more]}) == 3

    found = lookup_copy_by_barcode("BK-PUC-001")
    assert found is not None
    assert found["title"].title == "Fundamentals of Physics"
    assert found["copy"].status == "Available"

    assert lookup_copy_by_barcode("UNKNOWN-BOOK-999") is None

    # Duplicate barcode must be rejected
    with pytest.raises(ValueError, match="already assigned"):
        add_copies_to_title(admin, bt.id, count=1, explicit_barcode="BK-PUC-001")
    assert len(search_books(query="Halliday")) == 1


def test_delete_book_title(isolated_env):
    admin = isolated_env["admin"]
    with session_scope() as s:
        cat_id = s.scalar(select(Category.id).limit(1))

    bt, copies = create_book_title_with_copies(
        admin,
        title="Book Scheduled for Deletion",
        author_name="Test Author",
        category_id=cat_id,
        num_copies=1,
    )

    assert delete_book_title(admin, bt.id) == "Book Scheduled for Deletion"
    assert not any(book.id == bt.id for book in search_books(query="Book Scheduled for Deletion"))
