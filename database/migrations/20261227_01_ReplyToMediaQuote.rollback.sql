-- depends: 20261124_01_MediaTags

ALTER TABLE "base"."group"
    DROP COLUMN IF EXISTS reply_to_media_quote;

ALTER TABLE "base"."user"
    DROP COLUMN IF EXISTS reply_to_media_quote;
