-- depends: 20261124_01_MediaTags

ALTER TABLE "base"."group"
    ADD COLUMN reply_to_media_quote BOOLEAN NOT NULL DEFAULT FALSE;

ALTER TABLE "base"."user"
    ADD COLUMN reply_to_media_quote BOOLEAN NOT NULL DEFAULT FALSE;
