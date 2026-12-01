[app]
title = Secure Notes
package.name = securenotes
package.domain = org.example
source.dir = .
source.include_exts = py,ttf
source.exclude_dirs = bin,.buildozer,.git,.github,__pycache__,sample_data
version = 1.0
requirements = python3,kivy==2.3.0,pycryptodome,arabic-reshaper
orientation = portrait
fullscreen = 0
android.archs = arm64-v8a
android.accept_sdk_license = True
android.allow_backup = False

# Use the last stable python-for-android release (Python 3.11).
# The newest development version uses Python 3.14, which Kivy 2.3 does not support.
p4a.branch = v2024.01.21
android.api = 33
android.minapi = 24
android.ndk = 25b

[buildozer]
log_level = 2
warn_on_root = 0
