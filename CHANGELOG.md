# Changelog

What changed in each release, for people who use storylog. The changes for the next release are in [changes](https://github.com/valentincalomme/storylog/tree/main/changes).

<!-- towncrier release notes start -->

## 0.1.0rc1 (2027-01-02)

### Added

- Add support for Python 3.11. Importing storylog there makes `logging` use the record that a filter returns, as it does from Python 3.12.

### Changed

- Make the package smaller by leaving out comments and the long explanations at the top of modules. The docstrings of public classes and functions stay whole.


## 0.1.0rc0 (2027-01-01)

### Added

- Add typed log events, flows that check them, and exports for process mining, on top of Python's `logging`.
