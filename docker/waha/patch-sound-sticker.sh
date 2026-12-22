#!/bin/sh
set -eu

test "$(grep -Fc 'case __.MediaType_STICKER:' server/messages.go)" = 1
sed -i '/case __\.MediaType_STICKER:/a\
			if req.Media.Mimetype == soundStickerMIME {\
				message, err = buildSoundSticker(ctx, req.Media.Content, contextInfo,\
					func(ctx context.Context, content []byte, mediaType whatsmeow.MediaType) (whatsmeow.UploadResponse, error) {\
						return cli.UploadMedia(ctx, jid, content, mediaType)\
					})\
				if err != nil {\
					return nil, err\
				}\
				break\
			}' server/messages.go

gofmt -w server/messages.go
