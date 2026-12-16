"""Brazilian public security data from SINESP VDE since 2015.

Python version of the R package BrazilCrime. Both read the same dated copies of
the SINESP VDE database, published every month on GitHub, so results are the
same in R and Python for the same ``data_version``.

The functions report the version of the database used, incomplete series and
methodological notes as messages of the logger ``"brazilcrime"``, printed to
stderr. To silence them::

    import logging
    logging.getLogger("brazilcrime").setLevel(logging.WARNING)
"""

import logging
import sys
from importlib.metadata import version

from ._dados import sinesp_vde_cache
from .mvi import get_sinesp_vde_mvi
from .vde import (
    get_sinesp_vde_data,
    sinesp_vde_dicionario,
    sinesp_vde_info,
    sinesp_vde_notas,
    sinesp_vde_pop,
)

__version__ = version("brazilcrime")

__all__ = [
    "get_sinesp_vde_data",
    "get_sinesp_vde_mvi",
    "sinesp_vde_cache",
    "sinesp_vde_dicionario",
    "sinesp_vde_info",
    "sinesp_vde_notas",
    "sinesp_vde_pop",
]

_log = logging.getLogger("brazilcrime")
if not _log.handlers:
    _handler = logging.StreamHandler(sys.stderr)
    _handler.setFormatter(logging.Formatter("%(message)s"))
    _log.addHandler(_handler)
    _log.setLevel(logging.INFO)
    _log.propagate = False
