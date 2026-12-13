from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.profile_about_me import ProfileAboutMe
from app.schemas.profile_about_me import ProfileAboutMeUpdate


def get_about_me(db: Session) -> ProfileAboutMe:
    entry = db.query(ProfileAboutMe).filter(ProfileAboutMe.id == 1).first()
    if entry is None:
        entry = ProfileAboutMe(id=1, description="")
        db.add(entry)
        try:
            db.commit()
        except IntegrityError:
            # A concurrent first visit may already have created the singleton.
            db.rollback()
            entry = db.get(ProfileAboutMe, 1)
            if entry is None:
                raise
        else:
            db.refresh(entry)
    return entry


def update_about_me(db: Session, data: ProfileAboutMeUpdate) -> ProfileAboutMe:
    entry = get_about_me(db)
    entry.description = data.description
    db.commit()
    db.refresh(entry)
    return entry
