# Copyright (c) 2014-present PlatformIO <contact@platformio.org>
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#    http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Generates the Hardware pages of the PlatformIO Docs (Docusaurus Markdown).

Writes platforms, frameworks and boards pages to ``docs/docs/hardware/`` and
refreshes the generated tail (after ``<!-- begin_platforms -->``) of the
Debugging guide and the debug probe pages.
"""

import functools
import json
import os
import re
import sys
import tempfile
from urllib.parse import ParseResult, urlparse, urlunparse

sys.path.append("..")

import click  # noqa: E402

from platformio import fs  # noqa: E402
from platformio.package.manager.platform import PlatformPackageManager  # noqa: E402
from platformio.platform.factory import PlatformFactory  # noqa: E402

SKIP_DEBUG_TOOLS = ["esp-bridge", "esp-builtin", "dfu"]

STATIC_FRAMEWORK_DATA = {
    "arduino": {
        "title": "Arduino",
        "description": (
            "Arduino Wiring-based Framework allows writing cross-platform software "
            "to control devices attached to a wide range of Arduino boards to "
            "create all kinds of creative coding, interactive objects, spaces "
            "or physical experiences."
        ),
    },
    "cmsis": {
        "title": "CMSIS",
        "description": (
            "Vendor-independent hardware abstraction layer for the Cortex-M processor series"
        ),
    },
    "freertos": {
        "title": "FreeRTOS",
        "description": (
            "FreeRTOS is a real-time operating system kernel for embedded devices "
            "that has been ported to 40 microcontroller platforms."
        ),
    },
}

DOCS_ROOT_DIR = os.path.realpath(
    os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "docs")
)
CONTENT_DIR = os.path.join(DOCS_ROOT_DIR, "docs")
GENERATED_MARKER = "<!-- begin_platforms -->"
EDIT_URL = (
    "https://github.com/platformio/platformio-core/blob/develop/scripts/docspregen.py"
)

# Hand-written pages the generated content links to: (doc path, link text)
DOC_REFS = {
    "projectconf": (
        "reference/platformio-ini/index",
        "platformio.ini",
    ),
    "projectconf_env_platform": ("reference/platformio-ini/env/platform", "platform"),
    "projectconf_env_framework": (
        "reference/platformio-ini/env/framework",
        "framework",
    ),
    "projectconf_env_board": ("reference/platformio-ini/env/board", "board"),
    "projectconf_upload_protocol": (
        "reference/platformio-ini/env/upload-protocol",
        "upload_protocol",
    ),
    "projectconf_debug_tool": ("reference/platformio-ini/env/debug-tool", "debug_tool"),
    "piodebug": ("guides/debugging/index", "Debugging"),
    "debugging_tools": (
        "guides/debugging/index#debugging-tools",
        "Tools & Debug Probes",
    ),
    "platformio_udev_rules": ("get-started/install/udev-rules", "udev rules"),
    "cmd_boards": ("reference/cli/pio-boards", "pio boards"),
}

REGCLIENT = PlatformPackageManager().get_registry_client_instance()


def reg_package_url(type_, owner, name):
    if type_ == "library":
        type_ = "libraries"
    else:
        type_ += "s"
    return f"https://registry.platformio.org/{type_}/{owner}/{name}"


def campaign_url(url, source="platformio.org", medium="docs"):
    data = urlparse(url)
    query = data.query
    if query:
        query += "&"
    query += "utm_source=%s&utm_medium=%s" % (source, medium)
    return urlunparse(
        ParseResult(
            data.scheme, data.netloc, data.path, data.params, query, data.fragment
        )
    )


#
# Markdown helpers
#


def slugify(name):
    """URL slug used for generated pages: lowercase, no "_" or "."."""
    return name.lower().replace("_", "-").replace(".", "-")


def platform_doc(name):
    return "hardware/platforms/%s" % slugify(name)


def framework_doc(name):
    return "hardware/frameworks/%s" % slugify(name)


def board_doc(platform, board_id):
    return "hardware/boards/%s/%s" % (slugify(platform), slugify(board_id))


def debug_probe_doc(tool):
    return "hardware/debug-probes/%s" % tool


def partial_name(name, kind):
    """Hand-written content imported into a generated page."""
    return "_%s-%s.md" % (slugify(name), kind)


def partials_for(doc):
    directory = os.path.join(CONTENT_DIR, os.path.dirname(doc))
    name = os.path.basename(doc)
    return {
        kind: partial
        for kind in ("extra", "debug")
        for partial in [partial_name(name, kind)]
        if os.path.isfile(os.path.join(directory, partial))
    }


def doc_file(doc):
    """File name (with extension) of a document path, e.g. for links."""
    for ext in (".mdx", ".md"):
        if os.path.isfile(os.path.join(CONTENT_DIR, doc + ext)):
            return doc + ext
    if doc.startswith(("hardware/platforms/", "hardware/frameworks/")):
        return doc + (".mdx" if partials_for(doc) else ".md")
    return doc + ".md"


def link(from_doc, to_doc, text, anchor=None):
    to_doc, _, inline_anchor = to_doc.partition("#")
    anchor = anchor or inline_anchor
    url = os.path.relpath(doc_file(to_doc), os.path.dirname(from_doc) or ".")
    if not url.startswith("."):
        url = "./" + url
    if anchor:
        url += "#" + anchor
    return "[%s](%s)" % (md_escape(text), url)


def ref(from_doc, key):
    doc, text = DOC_REFS[key]
    return link(from_doc, doc, text)


def md_escape(text, table=False):
    text = str(text or "").strip()
    text = text.replace("\\", "\\\\")
    for char in "`*[]<{}~":
        text = text.replace(char, "\\" + char)
    text = re.sub(r"(?<![A-Za-z0-9])_|_(?![A-Za-z0-9])", r"\\_", text)
    text = " ".join(text.split())
    if table:
        text = text.replace("|", "\\|")
    return text


def md_table(headers, rows):
    lines = ["| " + " | ".join(headers) + " |"]
    lines.append("|" + "|".join(["---"] * len(headers)) + "|")
    for row in rows:
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines)


def front_matter(title, description=None, **extra):
    data = {"title": title, "custom_edit_url": EDIT_URL}
    if description:
        data["description"] = description
    data.update(extra)
    lines = ["---"]
    for key, value in data.items():
        lines.append("%s: %s" % (key, json.dumps(value)))
    lines.append("---")
    return "\n".join(lines)


def import_partials(partials):
    lines = []
    for kind, partial in sorted(partials.items()):
        lines.append("import %s from './%s';" % (_component_name(kind), partial))
    return "\n".join(lines)


def _component_name(kind):
    return {"extra": "Extra", "debug": "DebugExtra"}[kind]


def write_doc(doc, content):
    path = os.path.join(CONTENT_DIR, doc_file(doc))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    # Drop a stale page with the other extension (".md" <-> ".mdx")
    for ext in (".md", ".mdx"):
        other = os.path.join(CONTENT_DIR, doc + ext)
        if other != path and os.path.isfile(other):
            os.remove(other)
    with open(path, "w", encoding="utf-8") as fp:
        fp.write(content.rstrip() + "\n")


#
# Data
#


def install_platforms():
    print("Installing platforms...")
    page = 1
    pm = PlatformPackageManager()
    while True:
        result = REGCLIENT.list_packages(qualifiers=dict(types=["platform"]), page=page)
        for item in result["items"]:
            spec = "%s/%s" % (item["owner"]["username"], item["name"])
            skip_conds = [
                item["owner"]["username"] != "platformio",
                item["tier"] == "community",
            ]
            if all(skip_conds):
                click.secho("Skip community platform: %s" % spec, fg="yellow")
                continue
            pm.install(spec, skip_dependencies=True)
        page += 1
        if not result["items"] or result["page"] * result["limit"] >= result["total"]:
            break


@functools.cache
def get_frameworks():
    items = {}
    for platform in PlatformPackageManager().get_installed():
        p = PlatformFactory.new(platform)
        for name, options in (p.frameworks or {}).items():
            if name in items:
                continue
            if name in STATIC_FRAMEWORK_DATA:
                items[name] = dict(
                    name=name,
                    title=STATIC_FRAMEWORK_DATA[name]["title"],
                    description=STATIC_FRAMEWORK_DATA[name]["description"],
                )
                continue
            title = options.get("title") or name.title()
            description = options.get("description")
            if "package" in options:
                regdata = REGCLIENT.get_package(
                    "tool",
                    p.packages[options["package"]].get("owner", "platformio"),
                    options["package"],
                )
                title = regdata["title"] or title
                description = regdata["description"]
            items[name] = dict(name=name, title=title, description=description)
    return sorted(items.values(), key=lambda item: item["name"])


def is_compat_platform_and_framework(platform, framework):
    p = PlatformFactory.new(platform)
    return framework in (p.frameworks or {}).keys()


@functools.cache
def debug_probe_title(tool):
    path = os.path.join(CONTENT_DIR, debug_probe_doc(tool) + ".md")
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as fp:
            match = re.search(r"^# (.+?)(?: \{#[^}]+\})?$", fp.read(), re.M)
            if match:
                return match.group(1)
    return tool


#
# Content blocks
#


def generate_boards_table(from_doc, boards, skip_columns=None):
    columns = ["Name", "Platform", "Debug", "MCU", "Frequency", "Flash", "RAM"]
    columns = [c for c in columns if not skip_columns or c not in skip_columns]
    rows = []
    for data in sorted(boards, key=lambda item: item["name"]):
        has_onboard_debug = data.get("debug") and any(
            t.get("onboard") for (_, t) in data["debug"]["tools"].items()
        )
        debug = "No"
        if has_onboard_debug:
            debug = "On-board"
        elif data.get("debug"):
            debug = "External"
        platform = PlatformFactory.new(data["platform"])
        values = {
            "Name": link(
                from_doc, board_doc(data["platform"], data["id"]), data["name"]
            ),
            "Platform": link(from_doc, platform_doc(data["platform"]), platform.title),
            "Debug": debug,
            "MCU": md_escape(data["mcu"].upper(), table=True),
            "Frequency": "%dMHz" % int(data["fcpu"] / 1000000.0),
            "Flash": fs.humanize_file_size(data["rom"]),
            "RAM": fs.humanize_file_size(data["ram"]),
        }
        rows.append([values[c] for c in columns])
    return md_table(columns, rows)


def generate_frameworks_contents(from_doc, frameworks, level=2):
    if not frameworks:
        return []
    rows = []
    known = set()
    for framework in get_frameworks():
        known.add(framework["name"])
        if framework["name"] not in frameworks:
            continue
        rows.append(
            [
                link(from_doc, framework_doc(framework["name"]), framework["title"]),
                md_escape(framework["description"], table=True),
            ]
        )
    if set(frameworks) - known:
        click.secho("Unknown frameworks %s " % (set(frameworks) - known), fg="red")
    return ["#" * level + " Frameworks", md_table(["Name", "Description"], rows)]


def generate_platforms_contents(from_doc, platforms, level=2):
    if not platforms:
        return []
    rows = []
    for name in sorted(platforms):
        p = PlatformFactory.new(name)
        rows.append(
            [
                link(from_doc, platform_doc(p.name), p.title),
                md_escape(p.description, table=True),
            ]
        )
    return ["#" * level + " Platforms", md_table(["Name", "Description"], rows)]


def generate_debug_contents(from_doc, boards, skip_board_columns=None, has_extra=False):
    skip_board_columns = list(skip_board_columns or []) + ["Debug"]
    onboard_debug = [
        b
        for b in boards
        if b.get("debug")
        and any(t.get("onboard") for (_, t) in b["debug"]["tools"].items())
    ]
    external_debug = [b for b in boards if b.get("debug") and b not in onboard_debug]
    if not onboard_debug and not external_debug:
        return []

    lines = [
        "## Debugging",
        "%s works with the boards below without extra configuration."
        % ref(from_doc, "piodebug"),
    ]
    if has_extra:
        lines.append("<%s />" % _component_name("debug"))
    lines.extend(
        [
            "### Debug probes",
            "Select a %s with the %s option in %s. Each board's page lists its "
            "compatible probes."
            % (
                link(from_doc, "guides/debugging/index#debugging-tools", "debug probe"),
                ref(from_doc, "projectconf_debug_tool"),
                ref(from_doc, "projectconf"),
            ),
            ":::warning\n\nMost debug probes need a driver or udev rules. See the "
            "probe's page for instructions.\n\n:::",
        ]
    )
    if onboard_debug:
        lines.extend(
            [
                "#### Boards with an on-board debug probe",
                "These boards are ready for debugging; no external probe is needed.",
                generate_boards_table(
                    from_doc, onboard_debug, skip_columns=skip_board_columns
                ),
            ]
        )
    if external_debug:
        lines.extend(
            [
                "#### Boards that need an external debug probe",
                "These boards support %s with an external debug probe. See each "
                "board's page for the compatible probes." % ref(from_doc, "piodebug"),
                generate_boards_table(
                    from_doc, external_debug, skip_columns=skip_board_columns
                ),
            ]
        )
    return lines


def generate_packages(from_doc, platform, packages, is_embedded):
    if not packages:
        return []
    rows = []
    for name, options in dict(sorted(packages.items())).items():
        if name == "toolchain-gccarmnoneeab":  # aceinna typo fix
            name = name + "i"
        package = REGCLIENT.get_package(
            "tool", options.get("owner", "platformio"), name
        )
        url = reg_package_url("tool", package["owner"]["username"], package["name"])
        rows.append(
            [
                "[%s](%s)" % (md_escape(package["name"], table=True), url),
                md_escape(package["description"], table=True),
            ]
        )
    lines = ["## Packages", md_table(["Name", "Description"], rows)]

    if is_embedded:
        if platform == "teensy":
            windows = (
                "Teensy programming uses only Windows built-in HID drivers. When "
                "Teensy is programmed to act as a USB Serial device, Windows XP, "
                "Vista, 7 and 8 require [this serial driver]"
                "(http://www.pjrc.com/teensy/serial_install.exe) is needed to access "
                "the COM port your program uses. No special driver installation is "
                "necessary on Windows 10."
            )
        else:
            windows = "Install the USB driver from the board manufacturer, if needed."
        lines.append(
            ":::warning\n\n"
            "**Linux:**\n\n"
            "- Install the %s.\n"
            "- On a Raspberry Pi, [enable the serial port]"
            "(https://hallard.me/enable-serial-port-on-raspberry-pi/).\n\n"
            "**Windows:**\n\n"
            "%s\n\n"
            ":::" % (ref(from_doc, "platformio_udev_rules"), windows)
        )
    return lines


def generate_boards_by_vendor(from_doc, boards, skip_columns=None):
    vendors = {}
    for board in boards:
        vendors.setdefault(board["vendor"], []).append(board)
    lines = [
        "## Boards",
        "To list the boards from the command line, use %s."
        % ref(from_doc, "cmd_boards"),
    ]
    for vendor, items in sorted(vendors.items()):
        lines.append("### %s" % md_escape(vendor))
        lines.append(generate_boards_table(from_doc, items, skip_columns=skip_columns))
    return lines


#
# Pages
#


def generate_platform(pkg):
    owner = pkg.metadata.spec.owner
    name = pkg.metadata.name
    doc = platform_doc(name)
    print("Processing platform: %s" % name)

    compatible_boards = [
        board
        for board in PlatformPackageManager().get_installed_boards()
        if name == board["platform"]
    ]

    p = PlatformFactory.new(name)
    assert p.repository_url.endswith(".git")
    github_url = p.repository_url[:-4]
    registry_url = reg_package_url("platform", owner, name)
    partials = partials_for(doc)

    lines = [
        front_matter(
            p.title,
            "The %s development platform for PlatformIO: configuration, "
            "frameworks, packages, debugging and boards." % p.title,
        )
    ]
    if partials:
        lines.append(import_partials(partials))
    lines.append("# %s" % md_escape(p.title))
    lines.append(
        "**Registry:** [%s](%s)  \n**Configuration:** %s = `%s/%s`"
        % (
            registry_url,
            registry_url,
            ref(doc, "projectconf_env_platform"),
            owner,
            name,
        )
    )
    lines.append(md_escape(p.description))
    lines.append(
        "Vendor website: [%s](%s)."
        % (urlparse(p.homepage).netloc or p.homepage, campaign_url(p.homepage))
    )

    if "extra" in partials:
        lines.append("<%s />" % _component_name("extra"))

    # Examples
    lines.append("## Examples")
    lines.append(
        "Example projects from the [%s platform repository](%s):"
        % (md_escape(p.title), campaign_url("%s/tree/master/examples" % github_url))
    )
    examples_dir = os.path.join(p.get_dir(), "examples")
    examples = []
    if os.path.isdir(examples_dir):
        for eitem in os.listdir(examples_dir):
            example_dir = os.path.join(examples_dir, eitem)
            if not os.path.isdir(example_dir) or not os.listdir(example_dir):
                continue
            url = "%s/tree/master/examples/%s" % (github_url, eitem)
            examples.append("- [%s](%s)" % (md_escape(eitem), campaign_url(url)))
    if examples:
        lines.append("\n".join(examples))

    # Debugging
    if compatible_boards:
        lines.extend(
            generate_debug_contents(
                doc,
                compatible_boards,
                skip_board_columns=["Platform"],
                has_extra="debug" in partials,
            )
        )

    # Development version of dev/platform
    board = "board = ...\n" if p.is_embedded() else ""
    lines.append("## Stable and upstream versions")
    lines.append(
        "Choose between the [stable releases](%s/releases) of the %s platform and "
        "its latest upstream version with the %s option in %s."
        % (
            github_url,
            md_escape(p.title),
            ref(doc, "projectconf_env_platform"),
            ref(doc, "projectconf"),
        )
    )
    lines.append("### Stable")
    lines.append(
        "```ini\n"
        "; Latest stable version, NOT recommended\n"
        "; Pin the version as shown below\n"
        "[env:latest_stable]\n"
        "platform = {name}\n"
        "{board}\n"
        "; Specific version\n"
        "[env:custom_stable]\n"
        "platform = {name}@x.y.z\n"
        "{board}"
        "```".format(name=p.name, board=board)
    )
    lines.append("### Upstream")
    lines.append(
        "```ini\n"
        "[env:upstream_develop]\n"
        "platform = {github_url}.git\n"
        "{board}"
        "```".format(github_url=github_url, board=board)
    )

    lines.extend(generate_packages(doc, name, p.packages, p.is_embedded()))

    # Frameworks
    compatible_frameworks = [
        framework["name"]
        for framework in get_frameworks()
        if is_compat_platform_and_framework(name, framework["name"])
    ]
    lines.extend(generate_frameworks_contents(doc, compatible_frameworks))

    # Boards
    if compatible_boards:
        lines.extend(
            generate_boards_by_vendor(doc, compatible_boards, skip_columns=["Platform"])
        )

    write_doc(doc, "\n\n".join(lines))


def update_platform_docs():
    for pkg in PlatformPackageManager().get_installed():
        generate_platform(pkg)


def generate_framework(type_, framework):
    print("Processing framework: %s" % type_)
    doc = framework_doc(type_)

    compatible_platforms = [
        pkg
        for pkg in PlatformPackageManager().get_installed()
        if is_compat_platform_and_framework(pkg.metadata.name, type_)
    ]
    compatible_boards = [
        board
        for board in PlatformPackageManager().get_installed_boards()
        if type_ in board["frameworks"]
    ]
    partials = partials_for(doc)

    lines = [
        front_matter(
            framework["title"],
            "The %s framework in PlatformIO: configuration, platforms, debugging "
            "and boards." % framework["title"],
        )
    ]
    if partials:
        lines.append(import_partials(partials))
    lines.append("# %s" % md_escape(framework["title"]))
    lines.append(
        "**Configuration:** %s = `%s`" % (ref(doc, "projectconf_env_framework"), type_)
    )
    lines.append(md_escape(framework["description"]))

    if "extra" in partials:
        lines.append("<%s />" % _component_name("extra"))

    if compatible_platforms:
        lines.extend(
            generate_platforms_contents(
                doc, [pkg.metadata.name for pkg in compatible_platforms]
            )
        )
        lines.append("## Examples")
        examples = []
        for pkg in compatible_platforms:
            p = PlatformFactory.new(pkg)
            examples.append(
                "- [%s for %s](%s)"
                % (
                    md_escape(framework["title"]),
                    md_escape(p.title),
                    campaign_url("%s/tree/master/examples" % p.repository_url[:-4]),
                )
            )
        lines.append("\n".join(examples))

    if compatible_boards:
        lines.extend(
            generate_debug_contents(
                doc, compatible_boards, has_extra="debug" in partials
            )
        )
        lines.extend(generate_boards_by_vendor(doc, compatible_boards))

    write_doc(doc, "\n\n".join(lines))


def update_framework_docs():
    for framework in get_frameworks():
        generate_framework(framework["name"], framework)


def update_boards():
    print("Updating boards...")
    doc = "hardware/boards/index"
    lines = [
        front_matter(
            "Boards",
            "All boards supported by PlatformIO, grouped by development platform.",
        )
    ]
    lines.append("# Boards")
    lines.append(
        "Every board PlatformIO supports, grouped by development platform. Each "
        "board page shows the board ID to use in the %s option, the hardware "
        "specification, and the upload and debugging options."
        % ref(doc, "projectconf_env_board")
    )
    lines.append(
        "To search boards from the command line, use %s." % ref(doc, "cmd_boards")
    )

    platforms = {}
    installed_boards = PlatformPackageManager().get_installed_boards()
    for data in installed_boards:
        platforms.setdefault(data["platform"], []).append(data)

    for platform, boards in sorted(platforms.items()):
        p = PlatformFactory.new(platform)
        lines.append("## %s" % md_escape(p.title))
        lines.append(
            "\n".join(
                "- %s" % link(doc, board_doc(platform, board["id"]), board["name"])
                for board in sorted(boards, key=lambda item: item["name"])
            )
        )
    write_doc(doc, "\n\n".join(lines))

    for data in installed_boards:
        update_embedded_board(data)


def update_embedded_board(board):
    doc = board_doc(board["platform"], board["id"])
    platform = PlatformFactory.new(board["platform"])
    board_config = platform.board_config(board["id"])

    board_manifest_url = platform.repository_url
    assert board_manifest_url
    if board_manifest_url.endswith(".git"):
        board_manifest_url = board_manifest_url[:-4]
    board_manifest_url += "/blob/master/boards/%s.json" % board["id"]

    variables = dict(
        id=board["id"],
        name=md_escape(board["name"]),
        platform=board["platform"],
        mcu=board_config.get("build", {}).get("mcu", ""),
        f_cpu=board["fcpu"],
        upload_protocol=board_config.get("upload.protocol", ""),
    )

    lines = [
        front_matter(
            board["name"],
            "%s (%s, %dMHz, %s flash, %s RAM): PlatformIO board ID, configuration, "
            "uploading and debugging."
            % (
                board["name"],
                board["mcu"].upper(),
                int(int(board["fcpu"]) / 1000000),
                fs.humanize_file_size(board["rom"]),
                fs.humanize_file_size(board["ram"]),
            ),
            displayed_sidebar="hardware",
        )
    ]
    lines.append("# %s" % md_escape(board["name"]))
    lines.append("## Hardware")
    lines.append(
        "Platform %s: %s"
        % (
            link(doc, platform_doc(board["platform"]), platform.title),
            md_escape(platform.description),
        )
    )
    lines.append(
        md_table(
            ["Specification", "Value"],
            [
                ["**Microcontroller**", md_escape(board["mcu"].upper(), table=True)],
                ["**Frequency**", "%dMHz" % int(int(board["fcpu"]) / 1000000)],
                ["**Flash**", fs.humanize_file_size(board["rom"])],
                ["**RAM**", fs.humanize_file_size(board["ram"])],
                [
                    "**Vendor**",
                    "[%s](%s)"
                    % (
                        md_escape(board["vendor"], table=True),
                        campaign_url(board["url"]),
                    ),
                ],
            ],
        )
    )

    # Configuration
    lines.append("## Configuration")
    lines.append(
        "Use the board ID `%s` in the %s option of %s:"
        % (board["id"], ref(doc, "projectconf_env_board"), ref(doc, "projectconf"))
    )
    lines.append(
        "```ini\n[env:{id}]\nplatform = {platform}\nboard = {id}\n```".format(
            **variables
        )
    )
    lines.append(
        "To override a setting of the board manifest [{id}.json]({url}) in a project "
        "environment, use an option named `board_` followed by the setting's JSON "
        "path, for example `board_build.mcu` or `board_build.f_cpu`:".format(
            url=board_manifest_url, **variables
        )
    )
    lines.append(
        "```ini\n"
        "[env:{id}]\n"
        "platform = {platform}\n"
        "board = {id}\n"
        "\n"
        "; change microcontroller\n"
        "board_build.mcu = {mcu}\n"
        "\n"
        "; change MCU frequency\n"
        "board_build.f_cpu = {f_cpu}L\n"
        "```".format(**variables)
    )

    # Uploading
    upload_protocols = board_config.get("upload.protocols", [])
    if len(upload_protocols) > 1:
        lines.append("## Uploading")
        lines.append("%s supports these upload protocols:" % variables["name"])
        lines.append(
            "\n".join("- `%s`" % protocol for protocol in sorted(upload_protocols))
        )
        lines.append("The default is `%s`." % variables["upload_protocol"])
        lines.append(
            "To use another one, set the %s option:"
            % ref(doc, "projectconf_upload_protocol")
        )
        lines.append(
            "```ini\n"
            "[env:{id}]\n"
            "platform = {platform}\n"
            "board = {id}\n"
            "\n"
            "upload_protocol = {upload_protocol}\n"
            "```".format(**variables)
        )

    # Debugging
    lines.append("## Debugging")
    if not board.get("debug"):
        lines.append(
            "%s does not support the %s yet."
            % (ref(doc, "piodebug"), variables["name"])
        )
    else:
        default_debug_tool = board_config.get_debug_tool_name()
        has_onboard_debug = any(
            t.get("onboard") for (_, t) in board["debug"]["tools"].items()
        )
        if has_onboard_debug:
            lines.append(
                "The {name} has an on-board debug probe: {debug} works without extra "
                "hardware.".format(debug=ref(doc, "piodebug"), **variables)
            )
        else:
            lines.append(
                "The {name} has no on-board debug probe: {debug} needs one of the "
                "external probes below.".format(debug=ref(doc, "piodebug"), **variables)
            )
        lines.append(
            "Select the probe with the %s option in %s. If you do not set it, the "
            "probe marked as default is used."
            % (ref(doc, "projectconf_debug_tool"), ref(doc, "projectconf"))
        )
        lines.append(
            ":::warning\n\nMost debug probes need a driver or udev rules. See the "
            "probe's page for instructions.\n\n:::"
        )
        rows = []
        for tool_name, tool_data in sorted(board["debug"]["tools"].items()):
            rows.append(
                [
                    (
                        "`%s`" % tool_name
                        if tool_name in SKIP_DEBUG_TOOLS
                        else link(
                            doc,
                            debug_probe_doc(tool_name),
                            debug_probe_title(tool_name),
                        )
                    ),
                    "Yes" if tool_data.get("onboard") else "",
                    "Yes" if tool_name == default_debug_tool else "",
                ]
            )
        lines.append(md_table(["Compatible probes", "On-board", "Default"], rows))

    if board["frameworks"]:
        lines.extend(generate_frameworks_contents(doc, board["frameworks"]))

    write_doc(doc, "\n\n".join(lines))


def replace_generated_tail(doc, lines):
    path = os.path.join(CONTENT_DIR, doc_file(doc))
    with open(path, encoding="utf-8") as fp:
        content = fp.read()
    if GENERATED_MARKER not in content:
        raise click.ClickException("%s has no %s marker" % (path, GENERATED_MARKER))
    head = content[: content.index(GENERATED_MARKER) + len(GENERATED_MARKER)]
    with open(path, "w", encoding="utf-8") as fp:
        fp.write(head + "\n\n" + "\n\n".join(lines).rstrip() + "\n")


def update_debugging():
    tool_to_platforms = {}
    tool_to_boards = {}
    vendors = {}
    platforms = []
    frameworks = []
    for data in PlatformPackageManager().get_installed_boards():
        if not data.get("debug"):
            continue

        for tool in data["debug"]["tools"]:
            tool = str(tool)
            tool_to_platforms.setdefault(tool, []).append(data["platform"])
            tool_to_boards.setdefault(tool, []).append(data["id"])

        platforms.append(data["platform"])
        frameworks.extend(data["frameworks"])
        vendors.setdefault(data["vendor"], []).append(data)

    platforms = sorted(set(platforms))
    frameworks = sorted(set(frameworks))

    doc = "guides/debugging/index"
    lines = ['<a id="debugging-platforms"></a>']
    lines.extend(generate_platforms_contents(doc, platforms))
    lines.extend(generate_frameworks_contents(doc, frameworks))
    lines.append("## Boards")
    for vendor, boards in sorted(vendors.items()):
        lines.append("### %s" % md_escape(vendor))
        lines.append(generate_boards_table(doc, boards))
    replace_generated_tail(doc, lines)

    # Debug tools
    for tool, platforms in tool_to_platforms.items():
        doc = debug_probe_doc(tool)
        if not os.path.isfile(os.path.join(CONTENT_DIR, doc + ".md")):
            if tool in SKIP_DEBUG_TOOLS:
                click.secho("Skipped debug tool `%s`" % tool, fg="yellow")
            else:
                click.secho("Unknown debug tool `%s`" % tool, fg="red")
            continue
        platforms = sorted(set(platforms))

        lines = generate_platforms_contents(doc, platforms)
        tool_frameworks = []
        for platform in platforms:
            for framework in frameworks:
                if is_compat_platform_and_framework(platform, framework):
                    tool_frameworks.append(framework)
        lines.extend(generate_frameworks_contents(doc, tool_frameworks))
        lines.append("## Boards")
        lines.append(
            generate_boards_table(
                doc,
                [
                    b
                    for b in PlatformPackageManager().get_installed_boards()
                    if b["id"] in tool_to_boards[tool]
                ],
            )
        )
        replace_generated_tail(doc, lines)


def update_project_examples():
    platform_readme_tpl = """
# {title}: development platform for [PlatformIO](https://platformio.org)

{description}

* [Home](https://platformio.org/platforms/{name}) (home page in PlatformIO Registry)
* [Documentation](https://docs.piolabs.com/hardware/platforms/{slug}) (advanced usage, packages, boards, frameworks, etc.)

# Examples

{examples}
"""
    framework_readme_tpl = """
# {title}: framework for [PlatformIO](https://platformio.org)

{description}

* [Home](https://platformio.org/frameworks/{name}) (home page in PlatformIO Registry)
* [Documentation](https://docs.piolabs.com/hardware/frameworks/{slug})

# Examples

{examples}
"""

    project_examples_dir = os.path.join(fs.get_source_dir(), "..", "examples")
    framework_examples_md_lines = {}
    embedded = []
    desktop = []

    for pkg in PlatformPackageManager().get_installed():
        p = PlatformFactory.new(pkg)
        github_url = p.repository_url[:-4]

        # Platform README
        platform_examples_dir = os.path.join(p.get_dir(), "examples")
        examples_md_lines = []
        if os.path.isdir(platform_examples_dir):
            for item in sorted(os.listdir(platform_examples_dir)):
                example_dir = os.path.join(platform_examples_dir, item)
                if not os.path.isdir(example_dir) or not os.listdir(example_dir):
                    continue
                url = "%s/tree/master/examples/%s" % (github_url, item)
                examples_md_lines.append("* [%s](%s)" % (item, url))

        readme_dir = os.path.join(project_examples_dir, "platforms", p.name)
        if not os.path.isdir(readme_dir):
            os.makedirs(readme_dir)
        with open(os.path.join(readme_dir, "README.md"), "w") as fp:
            fp.write(
                platform_readme_tpl.format(
                    name=p.name,
                    slug=slugify(p.name),
                    title=p.title,
                    description=p.description,
                    examples="\n".join(examples_md_lines),
                )
            )

        # Framework README
        for framework in get_frameworks():
            if not is_compat_platform_and_framework(p.name, framework["name"]):
                continue
            if framework["name"] not in framework_examples_md_lines:
                framework_examples_md_lines[framework["name"]] = []
            lines = []
            lines.append("- [%s](%s)" % (p.title, github_url))
            lines.extend("  %s" % line for line in examples_md_lines)
            lines.append("")
            framework_examples_md_lines[framework["name"]].extend(lines)

        # Root README
        line = "* [%s](%s)" % (p.title, "%s/tree/master/examples" % github_url)
        if p.is_embedded():
            embedded.append(line)
        else:
            desktop.append(line)

    # Frameworks
    frameworks = []
    for framework in get_frameworks():
        if framework["name"] not in framework_examples_md_lines:
            continue
        readme_dir = os.path.join(project_examples_dir, "frameworks", framework["name"])
        if not os.path.isdir(readme_dir):
            os.makedirs(readme_dir)
        with open(os.path.join(readme_dir, "README.md"), "w") as fp:
            fp.write(
                framework_readme_tpl.format(
                    name=framework["name"],
                    slug=slugify(framework["name"]),
                    title=framework["title"],
                    description=framework["description"],
                    examples="\n".join(framework_examples_md_lines[framework["name"]]),
                )
            )
        url = campaign_url(
            "https://docs.piolabs.com/hardware/frameworks/%s#examples"
            % slugify(framework["name"]),
            source="github",
            medium="examples",
        )
        frameworks.append("* [%s](%s)" % (framework["title"], url))

    with open(os.path.join(project_examples_dir, "README.md"), "w") as fp:
        fp.write("""# PlatformIO Project Examples

- [Development platforms](#development-platforms):
  - [Embedded](#embedded)
  - [Desktop](#desktop)
- [Frameworks](#frameworks)

## Development platforms

### Embedded

%s

### Desktop

%s

## Frameworks

%s
""" % ("\n".join(embedded), "\n".join(desktop), "\n".join(frameworks)))


def main():
    with tempfile.TemporaryDirectory() as tmp_dir:
        print("Core directory: %s" % tmp_dir)
        os.environ["PLATFORMIO_CORE_DIR"] = tmp_dir
        install_platforms()
        update_platform_docs()
        update_framework_docs()
        update_boards()
        update_debugging()
        update_project_examples()


if __name__ == "__main__":
    sys.exit(main())
