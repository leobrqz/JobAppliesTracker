from sqlalchemy import event
from sqlalchemy.orm import sessionmaker

from app.core.database import Base, build_engine
from app.models.profile_about_me import ProfileAboutMe
from app.services.profile_about_me import get_about_me


def test_concurrent_first_visit_preserves_existing_bio(tmp_path):
    engine = build_engine(f"sqlite:///{tmp_path / 'about.db'}")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)
    try:
        with session() as first:
            # A second request wins the race after the initial lookup.
            @event.listens_for(first, "before_flush", once=True)
            def insert_from_second_session(*_args):
                with session.begin() as second:
                    second.add(ProfileAboutMe(id=1, description="Existing bio"))

            assert get_about_me(first).description == "Existing bio"
            assert first.query(ProfileAboutMe).count() == 1
    finally:
        engine.dispose()
