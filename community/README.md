# Community projects

This directory links to independent work. A listing is optional. Authors publish updates and handle support in their own repositories. A listing does not imply a security review — native `.S5P` plugins share memory with the camera runtime.

## Reference plugins

- [Roki’s real-time LUT work](https://github.com/rileydeacon/s5-unlocker/issues/74) inspired the [unified service SDK example](../labs/sdk/). The current `S5UCORE.BIN` in the [S5 Plugin Pack](../docs/downloads/S5-Plugin-Pack.zip) includes `S5U_SVC_CORE`, `COLOUR_TABLE`, and drop-in `.S5P` discovery so service plugins run without a custom core.

## List a project

Open a pull request adding a short entry below (or use the [Community listing issue form](../.github/ISSUE_TEMPLATE/community_listing.yml)). Link to your releases page so you can ship future versions without editing this directory. Include:

- Project name, maintainer, source repository, and license
- Releases, installation, removal, and support links
- Minimum SDK / runtime version, required services or flags, compatible firmware, and conflicts
- Verification evidence (offline simulation, camera observation, or measured recordings)

Label abandoned projects **unmaintained**. Anyone continuing the work can list a fork under its own name.
