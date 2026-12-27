from security.types import EncryptedText
from sqlalchemy import Boolean, Column, func, Integer, String, text, Text, TIMESTAMP, UUID
from sqlalchemy.orm import relationship

from database.models import Base


class Group(Base):
    __tablename__ = "group"
    __table_args__ = {"schema": "base"}

    id = Column(Integer, primary_key=True)
    src_id = Column(String(100), unique=True, nullable=False)
    ext_id = Column(UUID, unique=True, nullable=False, server_default=text("uuid_generate_v4()"))
    name = Column(EncryptedText('group.name', True))
    description = Column(EncryptedText('group.description', False))
    profile_image_url = Column(EncryptedText('group.profile_image_url', False))
    auto_message = Column(Boolean, default=False, nullable=False)
    reply_to_media_quote = Column(Boolean, default=False, nullable=False)

    inserted_at = Column(TIMESTAMP, server_default=func.now())
    updated_at = Column(TIMESTAMP, server_default=func.now(), onupdate=func.now())

    messages = relationship("Message", back_populates="group")
    remembers = relationship("Remember", back_populates="group")
