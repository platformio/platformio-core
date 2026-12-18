# Release Notes

<a id="release-notes-6"></a>

## PlatformIO Core 6

Unlock the true potential of embedded software development with PlatformIO's collaborative ecosystem, embracing declarative principles, test-driven methodologies, and modern toolchains for unrivaled success.

### 6.3.0 (2026-??-??)

PlatformIO Core 6.3 moves PlatformIO Account to sign-in in a web browser, introduces scoped API tokens, and makes package installation faster and more robust on slow or unreliable networks.

#### Breaking changes

- `pio account` commands no longer accept or ask for a password. Removed the `-u/--username` and `-p/--password` options of `login`, the options of `register`, `password` and `forgot`, the profile options of `update` (`--email` stays), and `pio account token --password/--regenerate`. In CI and scripts, sign in with [PLATFORMIO_AUTH_TOKEN](https://docs.piolabs.com/reference/environment-variables#envvar-PLATFORMIO_AUTH_TOKEN) and a token from [pio account token create](https://docs.piolabs.com/reference/cli/pio-account/token/create)
- API tokens created before 6.3.0 stop working on 2027-12-31; create a new one with [pio account token create](https://docs.piolabs.com/reference/cli/pio-account/token/create)
- Removed the undocumented `--only-dependencies` option of [pio upgrade](https://docs.piolabs.com/reference/cli/pio-upgrade)
- [pio home](https://docs.piolabs.com/reference/cli/pio-home) now serves PlatformIO Home at a random session URL on each start, so a bookmarked `http://127.0.0.1:8008/` no longer opens it; open the URL it prints, or choose the session ID with [--session-id](https://docs.piolabs.com/reference/cli/pio-home#cmdoption-pio-home-session-id)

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

#### PlatformIO Home

- Fixed a vulnerability that let other users of the same computer, and web pages open in your browser, read and change your files and run programs through a running PlatformIO Home server. The server now refuses requests from other websites and accepts the session ID in the [PLATFORMIO_HOME_SESSION_ID](https://docs.piolabs.com/reference/environment-variables#envvar-PLATFORMIO_HOME_SESSION_ID) environment variable, which other users cannot read, unlike the command line

#### IDE Integration

- Added support for the [Neovim](https://docs.piolabs.com/guides/ide/neovim) text editor
- Preserved custom formatting, comments, and settings in `.vscode/extensions.json` during project initialization instead of overwriting the file ([issue #5473](https://github.com/platformio/platformio-core/issues/5473))

#### Command Line and Installation

- Improved [pio upgrade](https://docs.piolabs.com/reference/cli/pio-upgrade) to upgrade PlatformIO Core and its Python dependencies in one step, so a dependency conflict stops the upgrade instead of leaving PlatformIO Core with outdated dependencies
- Showed a clear error with the command to install `zeroconf` by hand when [pio device list --mdns](https://docs.piolabs.com/reference/cli/pio-device/list#cmdoption-pio-device-list-mdns) cannot install it
- Fixed path parsing in [pio ci](https://docs.piolabs.com/reference/cli/pio-ci) on Windows by using OS-native path separators for the `PLATFORMIO_CI_SRC` environment variable ([pull #5514](https://github.com/platformio/platformio-core/pull/5514))
- Fixed a lost login and settings when several PlatformIO processes (such as those started by an IDE) read and write the PlatformIO state at the same time
- Fixed an empty error message when the PlatformIO API could not be reached; it now names the cause and the host

### 6.2.0 (2026-09-05)

- Dropped support for Python 3.6, 3.7 and 3.8, requiring Python 3.9 or newer to run PlatformIO Core ([issue #5414](https://github.com/platformio/platformio-core/issues/5414))
- Removed support for static code analysis via PVS-Studio following its deprecation by the vendor ([pull #5360](https://github.com/platformio/platformio-core/pull/5360))
- Added a new `-p, --port` option to the [pio run](https://docs.piolabs.com/reference/cli/pio-run#cmdoption-pio-run-p) command, allowing users to set both `upload_port` and `monitor_port` simultaneously for a more streamlined workflow ([pull #5429](https://github.com/platformio/platformio-core/pull/5429))
- Added an option to [disable the 99-platformio-udev.rules](https://docs.piolabs.com/reference/cli/pio-settings#disable_udev_rules_check) check, providing greater flexibility in environments where system-level udev configuration is not required ([pull #5204](https://github.com/platformio/platformio-core/pull/5204))
- Introduced the [PLATFORMIO_DISABLE_UPGRADE_CHECK](https://docs.piolabs.com/reference/environment-variables#envvar-PLATFORMIO_DISABLE_UPGRADE_CHECK) environment variable, allowing users to disable upgrade availability checks when needed ([pull #5428](https://github.com/platformio/platformio-core/pull/5428))
- Upgraded the build engine to the latest version of SCons (4.11.1) to improve build performance, reliability, and compatibility with other tools and systems ([release notes](https://github.com/SCons/scons/releases/tag/4.11.1))
- Increased the maximum length of dependency version specifications to support long package URLs in project manifests ([issue #5459](https://github.com/platformio/platformio-core/issues/5459))
- Handled Windows path length limitations during package extraction by raising a descriptive error with instructions to [enable long paths](https://docs.piolabs.com/resources/faq/troubleshooting#package-manager) when a "FileNotFoundError" occurs ([issue #5500](https://github.com/platformio/platformio-core/issues/5500))
- Omitted skipped environments and test suites from the [Unit Testing](https://docs.piolabs.com/guides/unit-testing) summary output when filtering with `-e` or `-f` options ([issue #5402](https://github.com/platformio/platformio-core/issues/5402))
- Fixed an issue that could cause an infinite retry loop when a cached package mirror redirect repeatedly failed ([pull #5435](https://github.com/platformio/platformio-core/pull/5435))
- Fixed an issue where the library integrity metadata was not invalidated after correcting invalid version requirements ([issue #5232](https://github.com/platformio/platformio-core/issues/5232))
- Fixed an issue where [Unit Testing](https://docs.piolabs.com/guides/unit-testing) failed on Windows due to improper handling of `Serial.end()` ([issue #5359](https://github.com/platformio/platformio-core/issues/5359))
- Fixed an issue with floating-point precision in duration formatting that caused incorrect millisecond reporting ([issue #5424](https://github.com/platformio/platformio-core/issues/5424))
- Fixed an issue where the test suite status was incorrectly hardcoded as PASSED ([issue #5183](https://github.com/platformio/platformio-core/issues/5183))
- Fixed an issue where using a relative path with the `-d, --project-dir` option caused [pio device monitor](https://docs.piolabs.com/reference/cli/pio-device/monitor) to fail with a "FileNotFoundError" ([pull #5470](https://github.com/platformio/platformio-core/pull/5470))
- Fixed compatibility with `pipx`- and `uvx`-managed environments by ensuring the required `pip` dependency is available when installing Python-based tool packages ([issue #5305](https://github.com/platformio/platformio-core/issues/5305))
- Fixed an issue where debug flags with level specifications (such as `-g2`) were passed to the standalone assembler, causing fatal compilation errors on `.s` files ([issue #5005](https://github.com/platformio/platformio-core/issues/5005))
- Fixed a security vulnerability where ZIP archives containing relative path traversal entries (e.g., `../`) could alter permissions or timestamps of files outside the destination directory ([pull #5499](https://github.com/platformio/platformio-core/pull/5499))
- Fixed an unhandled `termios` exception when running [pio device monitor](https://docs.piolabs.com/reference/cli/pio-device/monitor) with redirected or non-TTY `stdin`, replacing the traceback with a clear user error ([pull #5503](https://github.com/platformio/platformio-core/pull/5503))
- Fixed an issue with improper static analysis report if project is analyzed in verbose mode ([issue #4943](https://github.com/platformio/platformio-core/issues/4943))
- Fixed an issue where the test framework library was unintentionally removed from the project dependencies when building a project outside of testing mode ([issue #5388](https://github.com/platformio/platformio-core/issues/5388))
- Fixed an issue where relative header paths provided via `-include` build flags were not resolved to absolute paths in `c_cpp_properties.json`, causing IntelliSense errors ([issue #5449](https://github.com/platformio/platformio-core/issues/5449))

### 6.1.19 (2026-02-04)

- Added support for Python 3.14
- Upgraded the [Doctest](https://docs.piolabs.com/guides/unit-testing/frameworks/doctest) testing framework to version 2.4.12, the [GoogleTest](https://docs.piolabs.com/guides/unit-testing/frameworks/doctest) to version 1.17.0, and the [Unity](https://docs.piolabs.com/guides/unit-testing/frameworks/unity) to version 2.6.1, incorporating the latest features and improvements for enhanced testing capabilities
- Enhanced compatibility with the CCLS language server, improving integration with editors like [Emacs](https://docs.piolabs.com/guides/ide/emacs), [Sublime Text](https://docs.piolabs.com/guides/ide/sublimetext), and [Vim](https://docs.piolabs.com/guides/ide/vim) ([issue #5186](https://github.com/platformio/platformio-core/issues/5186))
- Improved error messages for package installation to make it easier to understand when a package is missing or incompatible ([pull #5336](https://github.com/platformio/platformio-core/pull/5336)).
- Fixed a regression issue where custom build flags were not properly reflected in the [compile_commands.json](https://docs.piolabs.com/guides/compile-commands) file, ensuring accurate compilation database generation
- Fixed an issue where fully-qualified serial port URLs (e.g., `rfc2217://host:port`) were incorrectly treated as wildcard patterns ([issue #5225](https://github.com/platformio/platformio-core/issues/5225))
- Fixed an issue where the toolchain path in static analysis was not handled correctly if it contained spaces ([pull #5351](https://github.com/platformio/platformio-core/issues/5351))
- Fixed installation failure when the executable path contains spaces for `postinstall` scripts and handling both list and string command formats ([pull #5366](https://github.com/platformio/platformio-core/pull/5366))
- Fixed cleanup of the `.pio/libdeps` folder so that leftover libraries are properly removed when the [lib_deps](https://docs.piolabs.com/reference/platformio-ini/env/lib-deps) option is empty ([issue #5110](https://github.com/platformio/platformio-core/issues/5110))

### 6.1.18 (2025-03-11)

- Resolved a regression issue that prevented [PIO Home](https://docs.piolabs.com/get-started/platformio-home) from opening external links ([issue #5084](https://github.com/platformio/platformio-core/issues/5084))

### 6.1.17 (2025-02-13)

- Introduced the [PLATFORMIO_RUN_JOBS](https://docs.piolabs.com/reference/environment-variables#envvar-PLATFORMIO_RUN_JOBS) environment variable, allowing manual override of the number of parallel build jobs ([issue #5077](https://github.com/platformio/platformio-core/issues/5077))
- Added support for `tar.xz` tarball dependencies ([pull #4974](https://github.com/platformio/platformio-core/pull/4974))
- Ensured that dependencies of private libraries are no longer unnecessarily re-installed, optimizing dependency management and reducing redundant operations ([issue #4987](https://github.com/platformio/platformio-core/issues/4987))
- Resolved an issue where the `compiledb` target failed to properly escape compiler executable paths containing spaces ([issue #4998](https://github.com/platformio/platformio-core/issues/4998))
- Resolved an issue with incorrect path resolution when linking static libraries via the [build_flags](https://docs.piolabs.com/reference/platformio-ini/env/build-flags) option ([issue #5004](https://github.com/platformio/platformio-core/issues/5004))
- Resolved an issue where the `--project-dir` flag did not function correctly with the [pio check](https://docs.piolabs.com/reference/cli/pio-check) and [pio debug](https://docs.piolabs.com/reference/cli/pio-debug) commands ([issue #5029](https://github.com/platformio/platformio-core/issues/5029))
- Resolved an issue where the [LDF](https://docs.piolabs.com/guides/libraries/ldf) occasionally excluded bundled platform libraries from the dependency graph ([pull #4941](https://github.com/platformio/platformio-core/pull/4941))

### 6.1.16 (2024-09-26)

- Added support for Python 3.13
- Introduced the [PLATFORMIO_SYSTEM_TYPE](https://docs.piolabs.com/reference/environment-variables#envvar-PLATFORMIO_SYSTEM_TYPE) environment variable, enabling manual override of the detected system type for greater flexibility and control in custom build environments
- Enhanced internet connection checks by falling back to HTTPS protocol when HTTP (port 80) fails ([issue #4980](https://github.com/platformio/platformio-core/issues/4980))
- Upgraded the build engine to the latest version of SCons (4.8.1) to improve build performance, reliability, and compatibility with other tools and systems ([release notes](https://github.com/SCons/scons/releases/tag/4.8.1))
- Upgraded the [Doctest](https://docs.piolabs.com/guides/unit-testing/frameworks/doctest) testing framework to version 2.4.11, the [GoogleTest](https://docs.piolabs.com/guides/unit-testing/frameworks/doctest) to version 1.15.2, and the [Unity](https://docs.piolabs.com/guides/unit-testing/frameworks/unity) to version 2.6.0, incorporating the latest features and improvements for enhanced testing capabilities
- Corrected an issue where the incorrect public class was imported for the `DoctestTestRunner` ([issue #4949](https://github.com/platformio/platformio-core/issues/4949))

### 6.1.15 (2024-04-25)

- Resolved an issue where the [LDF](https://docs.piolabs.com/guides/libraries/ldf) couldn't locate a library dependency declared via version control system repository ([issue #4885](https://github.com/platformio/platformio-core/issues/4885))
- Resolved an issue related to the inaccurate detection of the Clang compiler ([pull #4897](https://github.com/platformio/platformio-core/pull/4897))

### 6.1.14 (2024-03-21)

- Introduced the `--json-output` option to the [pio test](https://docs.piolabs.com/reference/cli/pio-test) command, enabling users to generate test results in the JSON format
- Upgraded the build engine to the latest version of SCons (4.7.0) to improve build performance, reliability, and compatibility with other tools and systems ([release notes](https://github.com/SCons/scons/releases/tag/4.7.0))
- Broadened version support for the `pyelftools` dependency, enabling compatibility with lower versions and facilitating integration with a wider range of third-party tools ([issue #4834](https://github.com/platformio/platformio-core/issues/4834))
- Addressed an issue where passing a relative path (`--project-dir`) to the [pio project init](https://docs.piolabs.com/reference/cli/pio-project/init) command resulted in an error ([issue #4847](https://github.com/platformio/platformio-core/issues/4847))
- Enhanced [Static Code Analysis](https://docs.piolabs.com/guides/static-code-analysis) to accommodate scenarios where custom `src_dir` or `include_dir` are located outside the project folder ([pull #4874](https://github.com/platformio/platformio-core/pull/4874))
- Corrected the validation of `symlink://` [package specifications](https://docs.piolabs.com/reference/cli/pio-pkg/install#local-folder) , resolving an issue that caused the package manager to repeatedly reinstall dependencies ([pull #4870](https://github.com/platformio/platformio-core/pull/4870))
- Resolved an issue related to the relative package path in the [pio pkg publish](https://docs.piolabs.com/reference/cli/pio-pkg/publish) command
- Resolved an issue where the [LDF](https://docs.piolabs.com/guides/libraries/ldf) selected an incorrect library version ([issue #4860](https://github.com/platformio/platformio-core/issues/4860))
- Resolved an issue with the `hexlify` filter in the [device monitor](https://docs.piolabs.com/reference/cli/pio-device/monitor) command, ensuring proper representation of characters with Unicode code points higher than 127 ([issue #4732](https://github.com/platformio/platformio-core/issues/4732))

### 6.1.13 (2024-01-12)

- Expanded support for SCons variables declared in the legacy format `${SCONS_VARNAME}` ([issue #4828](https://github.com/platformio/platformio-core/issues/4828))

### 6.1.12 (2024-01-10)

- Added support for Python 3.12
- Introduced the capability to launch the debug server in a separate process ([issue #4722](https://github.com/platformio/platformio-core/issues/4722))
- Introduced a warning during the verification of MCU maximum RAM usage, signaling when the allocated RAM surpasses 100% ([issue #4791](https://github.com/platformio/platformio-core/issues/4791))
- Drastically enhanced the speed of project building when operating in verbose mode ([issue #4783](https://github.com/platformio/platformio-core/issues/4783))
- Upgraded the build engine to the latest version of SCons (4.6.0) to improve build performance, reliability, and compatibility with other tools and systems ([release notes](https://github.com/SCons/scons/releases/tag/4.6.0))
- Enhanced the handling of built-in variables in ["platformio.ini"](https://docs.piolabs.com/reference/platformio-ini) configuration file during [Interpolation of Values](https://docs.piolabs.com/reference/platformio-ini/interpolation) ([issue #4695](https://github.com/platformio/platformio-core/issues/4695))
- Enhanced PIP dependency declarations for improved reliability and extended support to include Python 3.6 ([issue #4819](https://github.com/platformio/platformio-core/issues/4819))
- Implemented automatic installation of missing dependencies when utilizing a SOCKS proxy ([issue #4822](https://github.com/platformio/platformio-core/issues/4822))
- Implemented a fail-safe mechanism to terminate a debugging session if an unknown CLI option is passed ([issue #4699](https://github.com/platformio/platformio-core/issues/4699))
- Rectified an issue where `${platformio.name}` erroneously represented `None` as the default [project name](https://docs.piolabs.com/reference/platformio-ini/platformio/name) ([issue #4717](https://github.com/platformio/platformio-core/issues/4717))
- Resolved an issue where the `COMPILATIONDB_INCLUDE_TOOLCHAIN` setting was not correctly applying to private libraries ([issue #4762](https://github.com/platformio/platformio-core/issues/4762))
- Resolved an issue where `get_systype()` inaccurately returned the architecture when executed within a Docker container on a 64-bit kernel with a 32-bit userspace ([issue #4777](https://github.com/platformio/platformio-core/issues/4777))
- Resolved an issue with incorrect handling of the `check_src_filters` option when used in multiple environments ([issue #4788](https://github.com/platformio/platformio-core/issues/4788))
- Resolved an issue where running [pio project metadata](https://docs.piolabs.com/reference/cli/pio-project/metadata) resulted in duplicated "include" entries ([issue #4723](https://github.com/platformio/platformio-core/issues/4723))
- Resolved an issue where native debugging failed on the host machine ([issue #4745](https://github.com/platformio/platformio-core/issues/4745))
- Resolved an issue where custom debug configurations were being inadvertently overwritten in VSCode's `launch.json` ([issue #4810](https://github.com/platformio/platformio-core/issues/4810))

### 6.1.11 (2023-08-31)

- Resolved a possible issue that may cause generated projects for [PlatformIO IDE for VSCode](https://docs.piolabs.com/guides/ide/vscode) to fail to launch a debug session because of a missing "objdump" binary when GDB is not part of the toolchain package
- Resolved a regression issue that resulted in the malfunction of the Memory Inspection feature within [PIO Home](https://docs.piolabs.com/get-started/platformio-home)

### 6.1.10 (2023-08-11)

- Resolved an issue that caused generated projects for [PlatformIO IDE for VSCode](https://docs.piolabs.com/guides/ide/vscode) to break when the `-iprefix` compiler flag was used
- Resolved an issue encountered while utilizing the [pio pkg exec](https://docs.piolabs.com/reference/cli/pio-pkg/exec) command on the Windows platform to execute Python scripts from a package
- Implemented a crucial improvement to the [pio run](https://docs.piolabs.com/reference/cli/pio-run) command, guaranteeing that the `monitor` target is not executed if any of the preceding targets, such as `upload`, encounter failures
- [Cppcheck](https://docs.piolabs.com/guides/static-code-analysis/tools/cppcheck) v2.11 with new checks, CLI commands and various analysis improvements
- Resolved a critical issue that arose on macOS ARM platforms due to the Python "requests" module, leading to a "ModuleNotFoundError: No module named 'chardet'" ([issue #4702](https://github.com/platformio/platformio-core/issues/4702))

### 6.1.9 (2023-07-06)

- Rectified a regression bug that occurred when the `-include` flag was passed via the [build_flags](https://docs.piolabs.com/reference/platformio-ini/env/build-flags) option as a relative path and subsequently expanded ([issue #4683](https://github.com/platformio/platformio-core/issues/4683))
- Resolved an issue that resulted in unresolved absolute toolchain paths when generating the [Compilation database "compile_commands.json"](https://docs.piolabs.com/guides/compile-commands) ([issue #4684](https://github.com/platformio/platformio-core/issues/4684))

### 6.1.8 (2023-07-05)

- Added a new `--lint` option to the [pio project config](https://docs.piolabs.com/reference/cli/pio-project/config) command, enabling users to efficiently perform linting on the ["platformio.ini"](https://docs.piolabs.com/reference/platformio-ini) configuration file
- Enhanced the parsing of the ["platformio.ini"](https://docs.piolabs.com/reference/platformio-ini) configuration file to provide comprehensive diagnostic information
- Expanded the functionality of the [library.json](https://docs.piolabs.com/reference/library-json) manifest by allowing the use of the underscore symbol in the [keywords](https://docs.piolabs.com/reference/library-json/keywords) field
- Optimized project integration templates to address the issue of long paths on Windows ([issue #4652](https://github.com/platformio/platformio-core/issues/4652))
- Refactored [Unit Testing](https://docs.piolabs.com/guides/unit-testing) engine to resolve compiler warnings with "-Wpedantic" option ([pull #4671](https://github.com/platformio/platformio-core/pull/4671))
- Eliminated erroneous warning regarding the use of obsolete PlatformIO Core when downgrading to the stable version ([issue #4664](https://github.com/platformio/platformio-core/issues/4664))
- Updated the [pio project metadata](https://docs.piolabs.com/reference/cli/pio-project/metadata) command to return C/C++ flags as parsed Unix shell arguments when dumping project build metadata
- Resolved a critical issue related to the usage of the `-include` flag within the [build_flags](https://docs.piolabs.com/reference/platformio-ini/env/build-flags) option, specifically when employing dynamic variables ([issue #4682](https://github.com/platformio/platformio-core/issues/4682))
- Removed PlatformIO IDE for Atom from the documentation as [Atom has been deprecated](https://github.blog/2022-06-08-sunsetting-atom/)

### 6.1.7 (2023-05-08)

- Introduced a new `--sample-code` option to the [pio project init](https://docs.piolabs.com/reference/cli/pio-project/init) command, which allows users to include sample code in the newly created project
- Added validation for [project working environment names](https://docs.piolabs.com/reference/platformio-ini/env#working-env-name) to ensure that they only contain lowercase letters `a-z`, numbers `0-9`, and special characters `_` (underscore) and `-` (hyphen)
- Added the ability to show a detailed library dependency tree only in [verbose mode](https://docs.piolabs.com/reference/cli/pio-run#cmdoption-pio-run-v), which can help you understand the relationship between libraries and troubleshoot issues more effectively ([issue #4517](https://github.com/platformio/platformio-core/issues/4517))
- Added the ability to run only the [device monitor](https://docs.piolabs.com/reference/cli/pio-device/monitor) when using the [pio run -t monitor](https://docs.piolabs.com/reference/cli/pio-run) command, saving you time and resources by skipping the build process
- Implemented a new feature to store device monitor logs in the project's `logs` folder, making it easier to access and review device monitor logs for your projects ([issue #4596](https://github.com/platformio/platformio-core/issues/4596))
- Improved support for projects located on Windows network drives, including Network Shared Folder, Dropbox, OneDrive, Google Drive, and other similar services ([issue #3417](https://github.com/platformio/platformio-core/issues/3417))
- Improved source file filtering functionality for the [Static Code Analysis](https://docs.piolabs.com/guides/static-code-analysis) feature, making it easier to analyze only the code you need to
- Upgraded the build engine to the latest version of SCons (4.5.2) to improve build performance, reliability, and compatibility with other tools and systems ([release notes](https://github.com/SCons/scons/releases/tag/4.5.2))
- Implemented a fix for shell injection vulnerabilities when converting INO files to CPP, ensuring your code is safe and secure ([issue #4532](https://github.com/platformio/platformio-core/issues/4532))
- Restored the project generator for the [NetBeans IDE](https://docs.piolabs.com/guides/ide/netbeans), providing you with more flexibility and options for your development workflow
- Resolved installation issues with PIO Remote on Raspberry Pi and other small form-factor PCs ([issue #4425](https://github.com/platformio/platformio-core/issues/4425), [issue #4493](https://github.com/platformio/platformio-core/issues/4493), [issue #4607](https://github.com/platformio/platformio-core/issues/4607))
- Resolved an issue where the [build_cache_dir](https://docs.piolabs.com/reference/platformio-ini/platformio/build-cache-dir) setting was not being recognized consistently across multiple environments ([issue #4574](https://github.com/platformio/platformio-core/issues/4574))
- Resolved an issue where organization details could not be updated using the [pio org update](https://docs.piolabs.com/reference/cli/pio-org/update) command
- Resolved an issue where the incorrect debugging environment was generated for VSCode in "Auto" mode ([issue #4597](https://github.com/platformio/platformio-core/issues/4597))
- Resolved an issue where native tests would fail if a custom program name was specified ([issue #4546](https://github.com/platformio/platformio-core/issues/4546))
- Resolved an issue where the PlatformIO [Debugging](https://docs.piolabs.com/guides/debugging) solution was not escaping the tool installation process into MI2 correctly ([issue #4565](https://github.com/platformio/platformio-core/issues/4565))
- Resolved an issue where multiple targets were not executed sequentially ([issue #4604](https://github.com/platformio/platformio-core/issues/4604))
- Resolved an issue where upgrading PlatformIO Core fails on Windows with Python 3.11 ([issue #4540](https://github.com/platformio/platformio-core/issues/4540))

### 6.1.6 (2023-01-23)

- Added support for Python 3.11
- Added a new [name](https://docs.piolabs.com/reference/platformio-ini/platformio/description) configuration option to customize a project name ([pull #4498](https://github.com/platformio/platformio-core/pull/4498))
- Made assets (templates, `99-platformio-udev.rules`) part of Python's module ([issue #4458](https://github.com/platformio/platformio-core/issues/4458))
- Updated [Clang-Tidy](https://docs.piolabs.com/guides/static-code-analysis/tools/clang-tidy) check tool to v15.0.5 with new diagnostics and bugfixes
- Removed dependency on the "zeroconf" package and install it only when a user lists mDNS devices (issue with zeroconf's LGPL license)
- Show the real error message instead of "Can not remove temporary directory" when ["platformio.ini"](https://docs.piolabs.com/reference/platformio-ini) configuration file is broken ([issue #4480](https://github.com/platformio/platformio-core/issues/4480))
- Fixed an issue with an incorrect test summary when a testcase name includes a colon ([issue #4508](https://github.com/platformio/platformio-core/issues/4508))
- Fixed an issue when [extends](https://docs.piolabs.com/reference/platformio-ini/env/extends) did not override options in the right order ([issue #4462](https://github.com/platformio/platformio-core/issues/4462))
- Fixed an issue when [pio pkg list](https://docs.piolabs.com/reference/cli/pio-pkg/list) and [pio pkg uninstall](https://docs.piolabs.com/reference/cli/pio-pkg/uninstall) commands fail if there are circular dependencies in the [library.json](https://docs.piolabs.com/reference/library-json) manifests ([issue #4475](https://github.com/platformio/platformio-core/issues/4475))

### 6.1.5 (2022-11-01)

- Added a new [enable_proxy_strict_ssl](https://docs.piolabs.com/reference/cli/pio-settings) setting to disable the proxy server certificate verification ([issue #4432](https://github.com/platformio/platformio-core/issues/4432))
- Documented [PlatformIO Core Proxy Configuration](https://docs.piolabs.com/get-started/install/proxy-configuration)
- Speeded up device port finder by avoiding loading board HWIDs from development platforms
- Improved caching of build metadata in debug mode
- Fixed an issue when [pio pkg install --storage-dir](https://docs.piolabs.com/reference/cli/pio-pkg/install) command requires PlatformIO project ([issue #4410](https://github.com/platformio/platformio-core/issues/4410))

### 6.1.4 (2022-08-12)

- Added support for accepting the original FileNode environment in a "callback" function when using [Build Middlewares](https://docs.piolabs.com/reference/scripting-api/middlewares) ([pull #4380](https://github.com/platformio/platformio-core/pull/4380))
- Improved device port finder when using dual channel UART converter ([issue #4367](https://github.com/platformio/platformio-core/issues/4367))
- Improved project dependency resolving when using the [pio project init --ide](https://docs.piolabs.com/reference/cli/pio-project/init) command
- Upgraded build engine to the SCons 4.4.0 ([release notes](https://github.com/SCons/scons/releases/tag/4.4.0))
- Keep custom "unwantedRecommendations" when generating projects for VSCode ([issue #4383](https://github.com/platformio/platformio-core/issues/4383))
- Do not resolve project dependencies for the `cleanall` target ([issue #4344](https://github.com/platformio/platformio-core/issues/4344))
- Warn about calling "env.BuildSources" in a POST-type script ([issue #4385](https://github.com/platformio/platformio-core/issues/4385))
- Fixed an issue when escaping macros/defines for IDE integration ([issue #4360](https://github.com/platformio/platformio-core/issues/4360))
- Fixed an issue when the "cleanall" target removes dependencies from all working environments ([issue #4386](https://github.com/platformio/platformio-core/issues/4386))

### 6.1.3 (2022-07-18)

- Fixed a regression bug when opening device monitor without any filters ([issue #4363](https://github.com/platformio/platformio-core/issues/4363))

### 6.1.2 (2022-07-18)

- Export a `PIO_UNIT_TESTING` macro to the project source files and dependent libraries in the [Unit Testing](https://docs.piolabs.com/guides/unit-testing) mode
- Improved detection of Windows architecture ([issue #4353](https://github.com/platformio/platformio-core/issues/4353))
- Warn about unknown [device monitor filters](https://docs.piolabs.com/reference/cli/pio-device/monitor#filters) ([issue #4362](https://github.com/platformio/platformio-core/issues/4362))
- Fixed a regression bug when [libArchive](https://docs.piolabs.com/reference/library-json/build/libarchive) option declared in the [library.json](https://docs.piolabs.com/reference/library-json) manifest was ignored ([issue #4351](https://github.com/platformio/platformio-core/issues/4351))
- Fixed an issue when the [pio pkg publish](https://docs.piolabs.com/reference/cli/pio-pkg/publish) command didn't work with Python 3.6 ([issue #4352](https://github.com/platformio/platformio-core/issues/4352))

### 6.1.1 (2022-07-11)

- Added new `monitor_encoding` project configuration option to configure [Device Monitor](https://docs.piolabs.com/reference/cli/pio-device/monitor) ([issue #4350](https://github.com/platformio/platformio-core/issues/4350))
- Allowed specifying project environments for [pio ci](https://docs.piolabs.com/reference/cli/pio-ci) command ([issue #4347](https://github.com/platformio/platformio-core/issues/4347))
- Show "TimeoutError" only in the verbose mode when can not find a serial port
- Fixed an issue when a serial port was not automatically detected if the board has predefined HWIDs
- Fixed an issue with endless scanning of project dependencies ([issue #4349](https://github.com/platformio/platformio-core/issues/4349))
- Fixed an issue with [LDF](https://docs.piolabs.com/guides/libraries/ldf) when incompatible libraries were used for the working project environment with the missed framework ([pull #4346](https://github.com/platformio/platformio-core/pull/4346))

### 6.1.0 (2022-07-06)

- **Device Manager**

  - Automatically reconnect device monitor if a connection fails
  - Added new [pio device monitor --no-reconnect](https://docs.piolabs.com/reference/cli/pio-device/monitor#cmdoption-pio-device-monitor-no-reconnect) option to disable automatic reconnection
  - Handle device monitor disconnects more gracefully ([issue #3939](https://github.com/platformio/platformio-core/issues/3939))
  - Improved a serial port finder for [Black Magic Probe](https://docs.piolabs.com/hardware/debug-probes/blackmagic) ([issue #4023](https://github.com/platformio/platformio-core/issues/4023))
  - Improved a serial port finder for a board with predefined HWIDs
  - Replaced `monitor_flags` with independent project configuration options: [monitor_parity](https://docs.piolabs.com/reference/platformio-ini/env/monitor-options#monitor-parity), [monitor_eol](https://docs.piolabs.com/reference/platformio-ini/env/monitor-options#monitor-eol), [monitor_raw](https://docs.piolabs.com/reference/platformio-ini/env/monitor-options#monitor-raw), [monitor_echo](https://docs.piolabs.com/reference/platformio-ini/env/monitor-options#monitor-echo)
  - Fixed an issue when the monitor filters were not applied in their order ([issue #4320](https://github.com/platformio/platformio-core/issues/4320))

- **Unit Testing**

  - Updated "Getting Started" documentation for [GoogleTest](https://docs.piolabs.com/guides/unit-testing/frameworks/googletest) testing and mocking framework
  - Export [Unit Testing](https://docs.piolabs.com/guides/unit-testing) flags only to the project build environment (`projenv`, files in "src" folder)
  - Merged the "building" stage with "uploading" for the embedded target ([issue #4307](https://github.com/platformio/platformio-core/issues/4307))
  - Do not resolve dependencies from the project "src" folder when the [test_build_src](https://docs.piolabs.com/reference/platformio-ini/env/test-options#test-build-src) option is not enabled
  - Do not immediately terminate a testing program when results are received
  - Fixed an issue when a custom [pio test --project-config](https://docs.piolabs.com/reference/cli/pio-test#cmdoption-pio-test-c) was not handled properly ([issue #4299](https://github.com/platformio/platformio-core/issues/4299))
  - Fixed an issue when testing results were wrong in the verbose mode ([issue #4336](https://github.com/platformio/platformio-core/issues/4336))

- **Build System**

  - Significantly improved support for [Pre & Post Actions](https://docs.piolabs.com/reference/scripting-api/actions)

    - Allowed to declare actions in the [PRE-type scripts](https://docs.piolabs.com/reference/scripting-api/launch-types) even if the target is not ready yet
    - Allowed library maintainers to use Pre & Post Actions in the library [extraScript](https://docs.piolabs.com/reference/library-json/build/extrascript)

  - Documented [Stringification](https://docs.piolabs.com/reference/platformio-ini/env/build-options#stringification) – converting a macro argument into a string constant ([issue #4310](https://github.com/platformio/platformio-core/issues/4310))

  - Added new [pio run --monitor-port](https://docs.piolabs.com/reference/cli/pio-run#cmdoption-pio-run-monitor-port) option to specify custom device monitor port to the `monitor` target ([issue #4337](https://github.com/platformio/platformio-core/issues/4337))

  - Added `env.StringifyMacro(value)` helper function for the [Advanced Scripting](https://docs.piolabs.com/guides/scripting)

  - Allowed to `Import("projenv")` in a library extra script ([issue #4305](https://github.com/platformio/platformio-core/issues/4305))

  - Fixed an issue when the [build_unflags](https://docs.piolabs.com/reference/platformio-ini/env/build-options#build-unflags) operation ignores a flag value ([issue #4309](https://github.com/platformio/platformio-core/issues/4309))

  - Fixed an issue when the [build_unflags](https://docs.piolabs.com/reference/platformio-ini/env/build-options#build-unflags) option was not applied to the `ASPPFLAGS` scope

  - Fixed an issue on Windows OS when flags were wrapped to the temporary file while generating the [Compilation database "compile_commands.json"](https://docs.piolabs.com/guides/compile-commands)

  - Fixed an issue with the [LDF](https://docs.piolabs.com/guides/libraries/ldf) when recursively scanning dependencies in the `chain` mode

  - Fixed a "PermissionError" on Windows when running "clean" or "cleanall" targets ([issue #4331](https://github.com/platformio/platformio-core/issues/4331))

- **Package Management**

  - Fixed an issue when library dependencies were installed for the incompatible project environment ([issue #4338](https://github.com/platformio/platformio-core/issues/4338))

- **Miscellaneous**

  - Warn about incompatible Bash version for the [Shell Completion](https://docs.piolabs.com/reference/cli/pio-system/completion) ([issue #4326](https://github.com/platformio/platformio-core/issues/4326))

### 6.0.2 (2022-06-01)

- Control [Unit Testing](https://docs.piolabs.com/guides/unit-testing) verbosity with a new multilevel [pio test -v](https://docs.piolabs.com/reference/cli/pio-test#cmdoption-pio-test-v) command option ([issue #4276](https://github.com/platformio/platformio-core/issues/4276))
- Follow symbolic links during searching for the unit test suites ([issue #4288](https://github.com/platformio/platformio-core/issues/4288))
- Show a warning when testing an empty project without a test suite ([issue #4278](https://github.com/platformio/platformio-core/issues/4278))
- Improved support for [Asking for input (prompts)](https://docs.piolabs.com/guides/scripting/examples/asking-for-input)
- Fixed an issue when the [build_src_flags](https://docs.piolabs.com/reference/platformio-ini/env/build-options#build-src-flags) option was applied outside the project scope ([issue #4277](https://github.com/platformio/platformio-core/issues/4277))
- Fixed an issue with debugging assembly files without preprocessor (".s")

### 6.0.1 (2022-05-17)

- Improved support for the renamed configuration options ([issue #4270](https://github.com/platformio/platformio-core/issues/4270))
- Fixed an issue when calling the built-in [pio device monitor](https://docs.piolabs.com/reference/cli/pio-device/monitor#filters) filters
- Fixed an issue when using [Interpolation of Values](https://docs.piolabs.com/reference/platformio-ini/interpolation) and merging str+int options ([issue #4271](https://github.com/platformio/platformio-core/issues/4271))

### 6.0.0 (2022-05-16)

Please check the [Migration guide from 5.x to 6.0](https://docs.piolabs.com/resources/migration).

- **Package Management**

  - New unified Package Management CLI (`pio pkg`):

    - [pio pkg exec](https://docs.piolabs.com/reference/cli/pio-pkg/exec) - run command from package tool ([issue #4163](https://github.com/platformio/platformio-core/issues/4163))
    - [pio pkg install](https://docs.piolabs.com/reference/cli/pio-pkg/install) - install the project dependencies or custom packages
    - [pio pkg list](https://docs.piolabs.com/reference/cli/pio-pkg/list) - list installed packages
    - [pio pkg outdated](https://docs.piolabs.com/reference/cli/pio-pkg/outdated) - check for project outdated packages
    - [pio pkg search](https://docs.piolabs.com/reference/cli/pio-pkg/search) - search for packages
    - [pio pkg show](https://docs.piolabs.com/reference/cli/pio-pkg/show) - show package information
    - [pio pkg uninstall](https://docs.piolabs.com/reference/cli/pio-pkg/uninstall) - uninstall the project dependencies or custom packages
    - [pio pkg update](https://docs.piolabs.com/reference/cli/pio-pkg/update) - update the project dependencies or custom packages

  - Package Manifest

    - Added support for ["scripts"](https://docs.piolabs.com/reference/library-json#scripts) ([issue #485](https://github.com/platformio/platformio-core/issues/485))
    - Added support for [multi-licensed](https://docs.piolabs.com/reference/library-json#license) packages using SPDX Expressions ([issue #4037](https://github.com/platformio/platformio-core/issues/4037))
    - Added support for ["dependencies"](https://docs.piolabs.com/reference/library-json#dependencies) declared in a "tool" package manifest

  - Added support for [symbolic links](https://docs.piolabs.com/reference/cli/pio-pkg/install#local-folder) allowing pointing the local source folder to the Package Manager ([issue #3348](https://github.com/platformio/platformio-core/issues/3348))

  - Automatically install dependencies of the local (private) project libraries ([issue #2910](https://github.com/platformio/platformio-core/issues/2910))

  - Improved detection of a package type from the tarball archive ([issue #3828](https://github.com/platformio/platformio-core/issues/3828))

  - Ignore files according to the patterns declared in ".gitignore" when using the [pio package pack](https://docs.piolabs.com/reference/cli/pio-pkg/pack) command ([issue #4188](https://github.com/platformio/platformio-core/issues/4188))

  - Dropped automatic updates of global libraries and development platforms ([issue #4179](https://github.com/platformio/platformio-core/issues/4179))

  - Dropped support for the "pythonPackages" field in "platform.json" manifest in favor of [Extra Python Dependencies](https://docs.piolabs.com/guides/scripting/examples/extra-python-packages)

  - Fixed an issue when manually removed dependencies from the ["platformio.ini"](https://docs.piolabs.com/reference/platformio-ini) configuration file were not uninstalled from the storage ([issue #3076](https://github.com/platformio/platformio-core/issues/3076))

- **Unit Testing**

  - Refactored from scratch [Unit Testing](https://docs.piolabs.com/guides/unit-testing) solution and its documentation
  - New: [Test Hierarchy](https://docs.piolabs.com/guides/unit-testing/structure) ([issue #4135](https://github.com/platformio/platformio-core/issues/4135))
  - New: [Doctest](https://docs.piolabs.com/guides/unit-testing/frameworks/doctest) testing framework ([issue #4240](https://github.com/platformio/platformio-core/issues/4240))
  - New: [GoogleTest](https://docs.piolabs.com/guides/unit-testing/frameworks/googletest) testing and mocking framework ([issue #3572](https://github.com/platformio/platformio-core/issues/3572))
  - New: [Semihosting](https://docs.piolabs.com/guides/unit-testing/semihosting) ([issue #3516](https://github.com/platformio/platformio-core/issues/3516))
  - New: Hardware [Simulators](https://docs.piolabs.com/guides/unit-testing/simulators) for Unit Testing (QEMU, Renode, SimAVR, and custom solutions)
  - New: `test` [build configuration](https://docs.piolabs.com/guides/projects/build-configurations)
  - Added support for a [custom testing framework](https://docs.piolabs.com/guides/unit-testing/frameworks/custom)
  - Added support for a custom [testing command](https://docs.piolabs.com/reference/platformio-ini/env/test-options#test-testing-command)
  - Added support for a [custom Unity library](https://docs.piolabs.com/guides/unit-testing/frameworks/custom/examples/custom-unity-library) ([issue #3980](https://github.com/platformio/platformio-core/issues/3980))
  - Added support for the `socket://` and `rfc2217://` protocols using [test_port](https://docs.piolabs.com/reference/platformio-ini/env/test-options#test-port) option ([issue #4229](https://github.com/platformio/platformio-core/issues/4229))
  - List available project tests with a new [pio test --list-tests](https://docs.piolabs.com/reference/cli/pio-test#cmdoption-pio-test-list-tests) option
  - Pass extra arguments to the testing program with a new [pio test --program-arg](https://docs.piolabs.com/reference/cli/pio-test#cmdoption-pio-test-a) option ([issue #3132](https://github.com/platformio/platformio-core/issues/3132))
  - Generate reports in JUnit and JSON formats using the [pio test](https://docs.piolabs.com/reference/cli/pio-test) command ([issue #2891](https://github.com/platformio/platformio-core/issues/2891))
  - Provide more information when the native program crashed on a host (errored with a non-zero return code) ([issue #3429](https://github.com/platformio/platformio-core/issues/3429))
  - Improved automatic detection of a testing serial port ([issue #4076](https://github.com/platformio/platformio-core/issues/4076))
  - Fixed an issue when command line parameters (`--ignore`, `--filter`) do not override values defined in the ["platformio.ini"](https://docs.piolabs.com/reference/platformio-ini) configuration file ([issue #3845](https://github.com/platformio/platformio-core/issues/3845))
  - Renamed the "test_build_project_src" project configuration option to the [test_build_src](https://docs.piolabs.com/reference/platformio-ini/env/test-options#test-build-src)
  - Removed the "test_transport" option in favor of the [Custom "unity_config.h"](https://docs.piolabs.com/guides/unit-testing/frameworks/unity)

- **Static Code Analysis**

  - Updated analysis tools:

    - [Cppcheck](https://docs.piolabs.com/guides/static-code-analysis/tools/cppcheck) v2.7 with various checker improvements and fixed false positives

  - Added support for the custom [Clang-Tidy](https://docs.piolabs.com/guides/static-code-analysis/tools/clang-tidy) configuration file ([issue #4186](https://github.com/platformio/platformio-core/issues/4186))

  - Added ability to override a tool version using the [platform_packages](https://docs.piolabs.com/reference/platformio-ini/env/platform-options#platform-packages) option ([issue #3798](https://github.com/platformio/platformio-core/issues/3798))

  - Fixed an issue with improper handling of defects that don't specify a source file ([issue #4237](https://github.com/platformio/platformio-core/issues/4237))

- **Build System**

  - Show project dependency licenses when building in the verbose mode
  - Fixed an issue when [LDF](https://docs.piolabs.com/guides/libraries/ldf) ignores the project [lib_deps](https://docs.piolabs.com/reference/platformio-ini/env/library-options#lib-deps) while resolving library dependencies ([issue #3598](https://github.com/platformio/platformio-core/issues/3598))
  - Fixed an issue with calling an extra script located outside a project ([issue #4220](https://github.com/platformio/platformio-core/issues/4220))
  - Fixed an issue when GCC preprocessor was applied to the ".s" assembly files on case-sensitive OS such as Window OS ([issue #3917](https://github.com/platformio/platformio-core/issues/3917))
  - Fixed an issue when [LDF](https://docs.piolabs.com/guides/libraries/ldf) ignores [build_src_flags](https://docs.piolabs.com/reference/platformio-ini/env/build-options#build-src-flags) in the "deep+" mode ([issue #4253](https://github.com/platformio/platformio-core/issues/4253))

- **Integration**

  - Added a new build variable (`COMPILATIONDB_INCLUDE_TOOLCHAIN`) to include toolchain paths in the compilation database ([issue #3735](https://github.com/platformio/platformio-core/issues/3735))
  - Changed a default path for compilation database [compile_commands.json](https://docs.piolabs.com/guides/compile-commands) to the project root
  - Enhanced integration for Qt Creator ([issue #3046](https://github.com/platformio/platformio-core/issues/3046))

- **Project Configuration**

  - Extended [Interpolation of Values](https://docs.piolabs.com/reference/platformio-ini/interpolation) with `${this}` pattern ([issue #3953](https://github.com/platformio/platformio-core/issues/3953))
  - Embed environment name of the current section in the ["platformio.ini"](https://docs.piolabs.com/reference/platformio-ini) configuration file using `${this.__env__}` pattern
  - Renamed the "src_build_flags" project configuration option to the [build_src_flags](https://docs.piolabs.com/reference/platformio-ini/env/build-options#build-src-flags)
  - Renamed the "src_filter" project configuration option to the [build_src_filter](https://docs.piolabs.com/reference/platformio-ini/env/build-options#build-src-filter)

- **Miscellaneous**

  - Pass extra arguments to the [native](https://docs.piolabs.com/hardware/platforms/native) program with a new [pio run --program-arg](https://docs.piolabs.com/reference/cli/pio-run#cmdoption-pio-run-a) option ([issue #4246](https://github.com/platformio/platformio-core/issues/4246))
  - Improved PIO Remote setup on credit-card sized computers (Raspberry Pi, BeagleBon, etc) ([issue #3865](https://github.com/platformio/platformio-core/issues/3865))
  - Finally removed all tracks to the Python 2.7, the Python 3.6 is the minimum supported version.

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
