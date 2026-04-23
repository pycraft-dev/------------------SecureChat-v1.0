[app]
title = SecureChat
package.name = securechat
package.domain = ru.pycraftdev.securechat

source.dir = .
source.include_exts = py,png,jpg,kv,atlas,json,ico
source.include_patterns = assets/*,src/utils/translations.json

version = 1.0.0

requirements = python3,kivy==2.3.0,kivymd==1.2.0,requests,websocket-client,plyer,pillow,urllib3,certifi,chardet,idna

orientation = portrait
fullscreen = 0

icon.filename = %(source.dir)s/assets/icon.png
presplash.filename = %(source.dir)s/assets/icon.png

android.api = 33
android.minapi = 26
android.ndk_api = 26
android.archs = arm64-v8a, armeabi-v7a
android.allow_backup = True

android.permissions = INTERNET, READ_MEDIA_IMAGES, READ_MEDIA_VIDEO, READ_EXTERNAL_STORAGE, POST_NOTIFICATIONS, VIBRATE, REQUEST_INSTALL_PACKAGES

log_level = 2
warn_on_root = 1

[buildozer]
log_level = 2
build_dir = /tmp/securechat_build
