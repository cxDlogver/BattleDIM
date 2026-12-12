"""L-Town leakage detection and localization experiments."""

from .paths import REPOSITORY


# Editable installs expose this package first. Include the other research stages
# in its search path so source checkouts use the same imports as installed packages.
for package_parent in (
    REPOSITORY / "datasets",
    REPOSITORY / "datasets/l_town/scenario_generation",
    REPOSITORY / "leak_localization/methods",
):
    if package_parent.is_dir():
        __path__.append(str(package_parent))
