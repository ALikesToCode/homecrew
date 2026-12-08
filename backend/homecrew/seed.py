"""Load obviously fake demo data. Development only.

    python -m homecrew.seed            # refuses if the database already has users
    python -m homecrew.seed --reset    # empties every table first

Every demo account uses the password printed at the end.
"""

from __future__ import annotations

import argparse
import io
import sys
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from homecrew.config import Settings, get_settings
from homecrew.db import Base, make_engine, make_session_factory
from homecrew.models import (
    AvailabilityWindow,
    Booking,
    BookingEvent,
    BookingStatus,
    DocumentKind,
    Payment,
    PaymentStatus,
    ProfessionalProfile,
    ProfessionalService,
    Review,
    Role,
    Service,
    User,
    VerificationDocument,
    VerificationStatus,
)
from homecrew.security import hash_password
from homecrew.storage import save_document

DEMO_PASSWORD = "demo-password"  # noqa: S105  # pragma: allowlist secret

SERVICES = [
    ("Leak repair", "Plumbing", "Find and fix a leaking pipe, tap or cistern.", 49900, 60),
    (
        "Tap and mixer fitting",
        "Plumbing",
        "Fit or replace taps, mixers and shower heads.",
        39900,
        60,
    ),
    ("Fan installation", "Electrical", "Mount and wire a ceiling or wall fan.", 34900, 60),
    ("Wiring fault check", "Electrical", "Trace tripping breakers and faulty sockets.", 59900, 90),
    ("Kitchen deep clean", "Cleaning", "Degrease hob, chimney, tiles and cabinets.", 149900, 180),
    ("Bathroom deep clean", "Cleaning", "Descale tiles, fittings and glass.", 89900, 120),
    ("Washing machine service", "Appliance repair", "Diagnose and service a washer.", 54900, 90),
    ("AC service", "Appliance repair", "Filter clean, gas check and coil wash.", 69900, 90),
    ("Room repaint", "Painting", "One room, two coats, furniture covered.", 499900, 480),
    ("Pest control visit", "Pest control", "Gel and spray treatment for one flat.", 129900, 120),
]

# (name, city, years, services, verification)
PROFESSIONALS = [
    ("Demo Plumber Arun", "Kochi", 12, ["Leak repair", "Tap and mixer fitting"], "verified"),
    ("Demo Plumber Meera", "Kochi", 6, ["Leak repair"], "verified"),
    ("Demo Electrician Ravi", "Kochi", 9, ["Fan installation", "Wiring fault check"], "verified"),
    (
        "Demo Cleaner Fatima",
        "Bengaluru",
        4,
        ["Kitchen deep clean", "Bathroom deep clean"],
        "verified",
    ),
    (
        "Demo Technician Joseph",
        "Bengaluru",
        15,
        ["Washing machine service", "AC service"],
        "verified",
    ),
    ("Demo Painter Kiran", "Kochi", 3, ["Room repaint"], "pending"),
]

CUSTOMERS = [
    ("Demo Customer", "customer@example.com", "Kochi"),
    ("Demo Customer Two", "customer2@example.com", "Bengaluru"),
]

REVIEWS = [
    (5, "On time, explained the fix, cleaned up after."),
    (4, "Good work. Arrived a little late."),
    (5, "Sorted a problem two others could not."),
    (3, "Job done, but needed a second visit."),
]

# A one-page PDF, enough for the admin verification screen.
SAMPLE_PDF = (
    b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
    b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
    b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 144]>>endobj\n"
    b"trailer<</Root 1 0 R>>\n%%EOF\n"
)


def _email(name: str) -> str:
    return name.lower().replace("demo ", "").replace(" ", ".") + "@example.com"


def seed(db: Session, settings: Settings, now: datetime) -> dict[str, int]:
    password_hash = hash_password(DEMO_PASSWORD)
    tz = ZoneInfo(settings.timezone)

    services = {
        name: Service(
            name=name,
            category=category,
            description=description,
            base_price_minor=price,
            duration_minutes=minutes,
        )
        for name, category, description, price, minutes in SERVICES
    }
    db.add_all(services.values())

    admin = User(
        email="admin@example.com",
        password_hash=password_hash,
        full_name="Demo Admin",
        role=Role.ADMIN,
    )
    customers = [
        User(
            email=email, password_hash=password_hash, full_name=name, city=city, role=Role.CUSTOMER
        )
        for name, email, city in CUSTOMERS
    ]
    db.add(admin)
    db.add_all(customers)
    db.flush()

    pros: list[tuple[User, list[str]]] = []
    for index, (name, city, years, offered, status) in enumerate(PROFESSIONALS, start=1):
        user = User(
            email=_email(name),
            password_hash=password_hash,
            full_name=name,
            phone=f"+91 90000 1000{index}",
            city=city,
            role=Role.PROFESSIONAL,
        )
        db.add(user)
        db.flush()
        db.add(
            ProfessionalProfile(
                user_id=user.id,
                bio=f"Demo profile. {years} years in the trade.",
                experience_years=years,
                verification_status=VerificationStatus(status),
                verified_at=now if status == "verified" else None,
            )
        )
        for service_name in offered:
            service = services[service_name]
            db.add(
                ProfessionalService(
                    professional_id=user.id,
                    service_id=service.id,
                    price_minor=service.base_price_minor + 5000 * (index % 3),
                )
            )
        for weekday in range(6):  # Monday to Saturday
            db.add(
                AvailabilityWindow(
                    professional_id=user.id, weekday=weekday, start_time=time(9), end_time=time(18)
                )
            )
        stored = save_document(
            io.BytesIO(SAMPLE_PDF), settings.upload_dir, settings.max_upload_bytes
        )
        db.add(
            VerificationDocument(
                professional_id=user.id,
                kind=DocumentKind.ID_PROOF,
                original_name="demo-id.pdf",
                stored_name=stored.stored_name,
                content_type=stored.content_type,
                size_bytes=stored.size_bytes,
            )
        )
        pros.append((user, offered))

    # Past jobs so ratings and analytics have something to show.
    bookings = 0
    for index, (pro, offered) in enumerate(pros[:5]):
        for round_ in range(2):
            service = services[offered[round_ % len(offered)]]
            day = (now.astimezone(tz) - timedelta(days=3 + index * 4 + round_ * 9)).date()
            start = datetime.combine(day, time(10 + round_ * 3), tz)
            customer = customers[(index + round_) % len(customers)]
            booking = Booking(
                customer_id=customer.id,
                professional_id=pro.id,
                service_id=service.id,
                starts_at=start,
                ends_at=start + timedelta(minutes=service.duration_minutes),
                status=BookingStatus.COMPLETED,
                price_minor=service.base_price_minor,
                address="Demo address, not a real place",
                created_at=start - timedelta(days=2),
            )
            db.add(booking)
            db.flush()
            for old, new in [
                (None, BookingStatus.REQUESTED),
                (BookingStatus.REQUESTED, BookingStatus.ACCEPTED),
                (BookingStatus.ACCEPTED, BookingStatus.COMPLETED),
            ]:
                actor = customer.id if new == BookingStatus.REQUESTED else pro.id
                db.add(
                    BookingEvent(
                        booking_id=booking.id, actor_id=actor, from_status=old, to_status=new
                    )
                )
            db.add(
                Payment(
                    booking_id=booking.id,
                    amount_minor=booking.price_minor,
                    currency=settings.currency,
                    provider="fake",
                    provider_ref=f"fake_seed_{booking.id}",
                    status=PaymentStatus.PAID,
                    paid_at=booking.ends_at,
                )
            )
            rating, comment = REVIEWS[(index + round_) % len(REVIEWS)]
            db.add(
                Review(
                    booking_id=booking.id,
                    customer_id=customer.id,
                    professional_id=pro.id,
                    rating=rating,
                    comment=comment,
                )
            )
            bookings += 1
    db.commit()
    return {
        "services": len(services),
        "customers": len(customers),
        "professionals": len(pros),
        "bookings": bookings,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Load demo data")
    parser.add_argument("--reset", action="store_true", help="empty every table first")
    args = parser.parse_args(argv)

    settings = get_settings()
    if settings.environment == "production":
        print("Refusing to seed a production database.", file=sys.stderr)
        return 2
    engine = make_engine(settings.database_url)
    with make_session_factory(engine)() as db:
        if args.reset:
            names = ", ".join(t.name for t in Base.metadata.sorted_tables)
            db.execute(text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))
            db.commit()
        elif db.scalar(select(func.count(User.id))):
            print("The database already has users; run with --reset to start over.")
            return 1
        counts = seed(db, settings, datetime.now(UTC))
    engine.dispose()
    print("Seeded:", ", ".join(f"{n} {k}" for k, n in counts.items()))
    print(f"Demo accounts (password '{DEMO_PASSWORD}'):")
    print("  admin@example.com, customer@example.com, plumber.arun@example.com")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
