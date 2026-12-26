"""Water distribution experiments."""

from wdn_ld.leak_detection.methods.paths import LOCALIZATION, REPOSITORY


# Local prototypes are optional and are never included in a distribution.
_archive = REPOSITORY / LOCALIZATION / "history" / "methods"
if (_archive / "prototypes" / "__init__.py").is_file():
    __path__.append(str(_archive))
