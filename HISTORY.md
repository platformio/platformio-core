# Release Notes

<a id="release-notes-7"></a>

## PlatformIO Core 7

Unlock the true potential of embedded software development with PlatformIO's collaborative ecosystem, embracing declarative principles, test-driven methodologies, and modern toolchains for unrivaled success.

### 7.0.0 (2026-??-??)

PlatformIO Core 7.0 moves PlatformIO Account to sign-in in a web browser, introduces scoped API tokens, and makes package installation faster and more robust on slow or unreliable networks.

#### Breaking changes

- `pio account` commands no longer accept or ask for a password. Removed the `-u/--username` and `-p/--password` options of `login`, the options of `register`, `password` and `forgot`, the profile options of `update` (`--email` stays), and `pio account token --password/--regenerate`. In CI and scripts, sign in with [PLATFORMIO_AUTH_TOKEN](https://docs.piolabs.com/reference/environment-variables#envvar-PLATFORMIO_AUTH_TOKEN) and a token from [pio account token create](https://docs.piolabs.com/reference/cli/pio-account/token/create)
- API tokens created before 7.0.0 stop working on 2027-12-31; create a new one with [pio account token create](https://docs.piolabs.com/reference/cli/pio-account/token/create)
- Removed the undocumented `--only-dependencies` option of [pio upgrade](https://docs.piolabs.com/reference/cli/pio-upgrade)
- [pio home](https://docs.piolabs.com/reference/cli/pio-home) now serves PlatformIO Home at a random session URL on each start, so a bookmarked `http://127.0.0.1:8008/` no longer opens it; open the URL it prints, or choose the session ID with [--session-id](https://docs.piolabs.com/reference/cli/pio-home#cmdoption-pio-home-session-id)
- Deprecated [PIO Remote](https://docs.piolabs.com/resources/deprecated/pio-remote): it will be discontinued. The `pio remote` commands still work, but `pio --help` no longer lists them
- [pio test](https://docs.piolabs.com/reference/cli/pio-test) now fails a test on an embedded platform after 30 seconds without output; for longer silent tests, increase the new `test_timeout` option or turn it off with `0`

#### PlatformIO Account

- Added login in a web browser to [pio account login](https://docs.piolabs.com/reference/cli/pio-account/login): it shows a link and a code to approve in a browser, so passwords never go through the terminal, and single sign-on and two-factor authentication work
- Moved `pio account register` to a web browser; `password`, `update` and `forgot` now open the matching PlatformIO Account pages, and `destroy` is confirmed in a web browser
- Added [pio account token](https://docs.piolabs.com/reference/cli/pio-account/token) to create, list and revoke API tokens with scopes and an expiry of up to 365 days
- Added [pio org token](https://docs.piolabs.com/reference/cli/pio-org/token) to create, list and revoke API tokens owned by an organization, for CI that publishes the organization's packages
- Kept the session when a token refresh fails because of a server or network error, instead of logging out
- Improved the message shown when the session has expired: it now says so and asks to run `pio account login`
- Fixed repeated "Authorization session has been expired" errors on machines whose clock is off, such as boards and containers without RTC or NTP

#### Package Management

- Sped up package installation, especially for projects with many dependencies
- Reused a downloaded package from the local cache based on its checksum, avoiding repeated downloads of the same package
- Showed the PlatformIO Registry's message when it refuses a package download, and stopped the installation at a download limit
- Fixed package installation hanging indefinitely when the network connection stalled during a download
- Fixed a traceback on a network failure during a package download, and a failed download that stayed in the local cache and broke later installations

#### Build System

- Fixed undefine flags with a space (e.g., `-U MACRO`) in `build_flags` being passed to the compiler as a bare `-U` ([issue #5237](https://github.com/platformio/platformio-core/issues/5237))

#### Unit Testing

- Added support for simulators provided by a development platform: with `upload_protocol = renode`, [pio test](https://docs.piolabs.com/reference/cli/pio-test) builds the tests, runs them in Renode and ends by itself, without `test_testing_command` and `--without-uploading`
- Added the `test_timeout` option: testing stops with an error after this number of seconds without output
- Fixed tests reported as passed or skipped when the test program ended before the test framework reported the end of testing, or when the serial port could not be opened: they are now errored
- Fixed [GoogleTest](https://docs.piolabs.com/unit-testing/frameworks/googletest) results missed, and a wrong file name shown for [Unity](https://docs.piolabs.com/unit-testing/frameworks/unity) tests, when a simulator prints a prefix before each line
- Fixed a simulator that kept running after `pio test` was interrupted or its tests were done
- Fixed a build error in tests that use [Unity](https://docs.piolabs.com/unit-testing/frameworks/unity) with recent versions of the Zephyr framework, which no longer have the `sys/printk.h` header

#### PlatformIO Home

- Fixed a vulnerability that let other users of the same computer, and web pages open in your browser, read and change your files and run programs through a running PlatformIO Home server. The server now refuses requests from other websites and accepts the session ID in the [PLATFORMIO_HOME_SESSION_ID](https://docs.piolabs.com/reference/environment-variables#envvar-PLATFORMIO_HOME_SESSION_ID) environment variable, which other users cannot read, unlike the command line

#### IDE Integration

- Added support for the [Neovim](https://docs.piolabs.com/reference/third-party-ides/neovim) text editor
- Preserved custom formatting, comments, and settings in `.vscode/extensions.json` during project initialization instead of overwriting the file ([issue #5473](https://github.com/platformio/platformio-core/issues/5473))

#### Command Line and Installation

- Added the [--stable](https://docs.piolabs.com/reference/cli/pio-upgrade#cmdoption-pio-upgrade-stable) option to `pio upgrade` to return from a development version to the latest stable release
- Improved [pio upgrade](https://docs.piolabs.com/reference/cli/pio-upgrade) to upgrade PlatformIO Core and its Python dependencies in one step, so a dependency conflict stops the upgrade instead of leaving PlatformIO Core with outdated dependencies
- Showed a clear error with the command to install `zeroconf` by hand when [pio device list --mdns](https://docs.piolabs.com/reference/cli/pio-device/list#cmdoption-pio-device-list-mdns) cannot install it
- Fixed [pio upgrade](https://docs.piolabs.com/reference/cli/pio-upgrade) modifying a Homebrew installation with pip; it now shows the `brew` command to use
- Fixed path parsing in [pio ci](https://docs.piolabs.com/reference/cli/pio-ci) on Windows by using OS-native path separators for the `PLATFORMIO_CI_SRC` environment variable ([pull #5514](https://github.com/platformio/platformio-core/pull/5514))
- Fixed a lost login and settings when several PlatformIO processes (such as those started by an IDE) read and write the PlatformIO state at the same time
- Fixed an empty error message when the PlatformIO API could not be reached; it now names the cause and the host
- Fixed `--project-conf` being ignored by [pio check](https://docs.piolabs.com/reference/cli/pio-check) and [pio debug](https://docs.piolabs.com/reference/cli/pio-debug), and by [pio test](https://docs.piolabs.com/reference/cli/pio-test) after the first test: the default `platformio.ini` was used instead

<a id="release-notes-6"></a>

## PlatformIO Core 6

See [PlatformIO Core 6.0 history](https://github.com/platformio/platformio-core/blob/v6.2.0/HISTORY.rst).

<a id="release-notes-5"></a>

## PlatformIO Core 5

See [PlatformIO Core 5.0 history](https://github.com/platformio/platformio-core/blob/v5.2.5/HISTORY.rst).

<a id="release-notes-4"></a>

## PlatformIO Core 4

See [PlatformIO Core 4.0 history](https://github.com/platformio/platformio-core/blob/v4.3.4/HISTORY.rst).

## PlatformIO Core 3

See [PlatformIO Core 3.0 history](https://github.com/platformio/platformio-core/blob/v3.6.7/HISTORY.rst).

## PlatformIO Core 2

See [PlatformIO Core 2.0 history](https://github.com/platformio/platformio-core/blob/v2.11.2/HISTORY.rst).

## PlatformIO Core 1

See [PlatformIO Core 1.0 history](https://github.com/platformio/platformio-core/blob/v1.5.0/HISTORY.rst).

## PlatformIO Core Preview

See [PlatformIO Core Preview history](https://github.com/platformio/platformio-core/blob/v0.10.2/HISTORY.rst).
