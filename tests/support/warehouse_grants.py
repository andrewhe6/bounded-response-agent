"""The grant authority over the warehouse's grant checks."""

from integrations.warehouse.grant import WarehouseGrantChecks
from product.grants import GrantAuthority


class WarehouseGrantAuthority(GrantAuthority):
    def __init__(self) -> None:
        super().__init__(WarehouseGrantChecks())
