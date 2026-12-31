# Description
<!-- Please include a summary of the change and which issue is fixed. List any dependencies that are required for this change. -->

# Type of Change
<!-- Mark the relevant option with an "x" inside the brackets -->
- [ ] Bug fix (non-breaking change which fixes an issue)
- [ ] New feature (non-breaking change which adds functionality)
- [ ] Breaking change (fix or feature that would cause existing functionality to not work as expected)
- [ ] Documentation update
- [ ] Refactoring (no functional changes)

# Definition of Done
## For the developer

- [ ] Code conforms to defined coding standards
- [ ] Image builds in the CI are passing
- [ ] If necessary (at the developer's discretion), unit tests have been added for critical parts.
  - [ ] All unit tests run without error.
- [ ] Pull-Request contains a few explanations of what was done.
- [ ] A reviewer has been assigned.
- [ ] A tester has been assigned, if the GUI or a GUI related workflow logic is impacted by the PR (at the developer's discretion).

## For the tester
*Only required if relevant*
- [ ] The tester has successfully tested the new code on their development setup or on a suitable development server/devbox
- [ ] **The code can be merged** (from a functional perspective)

## For the code reviewer
*Required in every case*

- [ ] New code was successfully reviewed
- [ ] The reviewer fully understands the new code
- [ ] If comments could be added on unclear code, the developer has been informed.
- [ ] If unit tests could be added in certain places, the developer has been informed.
- [ ] The reviewer has successfully tested the new code on their development setup or on a suitable development server/devbox
- [ ] **The code can be merged** (from a code perspective)

# Screenshots / Evidence (if applicable)
<!-- If your changes affect the UI, please include screenshots or a short recording demonstrating the fix. -->

# Flytower
<!-- Only if relevant -->
Flytower: opengisch/flytower#

- [ ] Pinned to an unreleased Flytower PR (`@refs/pull/<n>/head` in `pyproject.toml`, `pr-<n>-worker` / `pr-<n>-exporter` in `compose.yml`), this PR stays a draft until it is released and the pin is bumped
- [ ] Flytower pin bumped to a release in `pyproject.toml` and both `compose.yml` images (label `flytower-bump`)

# Related Issues
<!-- Link any related issues here (e.g., Closes #123) -->
