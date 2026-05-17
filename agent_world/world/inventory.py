from __future__ import annotations

from copy import deepcopy
from typing import Any


class InventoryManager:
    def __init__(self, item_catalog: dict[str, Any]) -> None:
        self.items = {item["item_id"]: item for item in item_catalog.get("items", [])}

    def clone_item(self, item_id: str, quantity: int = 1) -> dict[str, Any]:
        item = deepcopy(self.items[item_id])
        item["quantity"] = quantity
        return item

    @staticmethod
    def add(inventory: list[dict[str, Any]], item: dict[str, Any], quantity: int = 1) -> None:
        if item.get("stackable"):
            for existing in inventory:
                if existing.get("item_id") == item["item_id"]:
                    existing["quantity"] = int(existing.get("quantity", 1)) + quantity
                    return
        copy = deepcopy(item)
        copy["quantity"] = quantity
        inventory.append(copy)

    @staticmethod
    def has(inventory: list[dict[str, Any]], item_id: str) -> bool:
        return any(item.get("item_id") == item_id and item.get("quantity", 0) > 0 for item in inventory)
