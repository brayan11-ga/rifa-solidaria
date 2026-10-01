from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import get_password_hash
from app.db.session import SessionLocal
from app.models.admin_user import AdminUser
from app.models.raffle import Raffle, RaffleNumber


def seed_numbers(db: Session) -> None:
    email = settings.ADMIN_EMAIL.strip().lower() if settings.ADMIN_EMAIL else None
    with db.begin():
        raffle = db.query(Raffle).filter(Raffle.id == settings.RAFFLE_ID).first()
        if raffle is None:
            raffle = Raffle(
                id=settings.RAFFLE_ID,
                name="Rifa Solidaria",
                description="Tus manos, su avance.",
                price_per_number=10000,
            )
            db.add(raffle)
            db.flush()

        existing_numbers = (
            db.query(RaffleNumber.number)
            .filter(RaffleNumber.raffle_id == settings.RAFFLE_ID)
            .all()
        )
        existing = {row[0] for row in existing_numbers}
        invalid = [number for number in existing if not number.isdigit() or not 100 <= int(number) <= 999]
        if invalid:
            raise RuntimeError("Raffle contains numbers outside the supported 100–999 range")

        db.add_all(
            RaffleNumber(raffle_id=settings.RAFFLE_ID, number=str(number), status="AVAILABLE")
            for number in range(100, 1000)
            if str(number) not in existing
        )

        admin = db.query(AdminUser).filter(AdminUser.email == email).first() if email else None
        if admin is None:
            if not email or not settings.ADMIN_PASSWORD:
                raise RuntimeError("Set ADMIN_EMAIL and a unique ADMIN_PASSWORD to create the first Super Admin")
            password = settings.ADMIN_PASSWORD
            weak_passwords = {"securepassword", "adminpassword", "password1234", "changeme123456"}
            if password.strip().casefold() in weak_passwords or password.casefold().startswith(("replace-", "change-")):
                raise RuntimeError("ADMIN_PASSWORD is a placeholder; choose a unique password")
            db.add(
                AdminUser(
                    email=email,
                    display_name=email.split("@", 1)[0],
                    password_hash=get_password_hash(password),
                    role="SUPER_ADMIN",
                )
            )
        elif admin.role != "SUPER_ADMIN":
            raise RuntimeError("The configured administrator account does not have SUPER_ADMIN access")

    count = db.query(RaffleNumber).filter(RaffleNumber.raffle_id == settings.RAFFLE_ID).count()
    db.commit()
    if count != 900:
        raise RuntimeError(f"Expected exactly 900 raffle numbers; found {count}")
    print(f"Rifa seeded with {count} numbers.")


if __name__ == "__main__":
    with SessionLocal() as db:
        seed_numbers(db)
