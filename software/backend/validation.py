import uuid
from datetime import datetime

PRIORITIES = ("Low", "Normal", "High", "Urgent")
MAX_QUANTITY_ML = 5000
MAX_LIQUID_LENGTH = 80


def validate_delivery(body: object, stations: list[dict], now: datetime) -> tuple[dict | None, dict[str, str]]:
    if not isinstance(body, dict):
        return None, {"pickupId": "Choose a pickup office."}

    errors: dict[str, str] = {}
    known = {station["id"]: station for station in stations}
    pickup = known.get(body.get("pickupId"))
    destination = known.get(body.get("destinationId"))

    if not isinstance(body.get("pickupId"), str) or pickup is None:
        errors["pickupId"] = "Choose a recorded office."
    if not isinstance(body.get("destinationId"), str) or destination is None:
        errors["destinationId"] = "Choose a recorded office."
    elif pickup is not None and pickup["id"] == destination["id"]:
        errors["destinationId"] = "Pickup and destination must be different offices."

    liquid = body.get("liquid")
    if not isinstance(liquid, str) or not liquid.strip():
        errors["liquid"] = "Enter the liquid name."
    elif len(liquid.strip()) > MAX_LIQUID_LENGTH:
        errors["liquid"] = f"Use a liquid name of {MAX_LIQUID_LENGTH} characters or fewer."

    quantity = _quantity(body.get("quantityMl"))
    if quantity is None or quantity < 1 or quantity > MAX_QUANTITY_ML:
        errors["quantity"] = f"Enter a whole number of millilitres from 1 to {MAX_QUANTITY_ML}."

    priority = body.get("priority")
    if priority not in PRIORITIES:
        errors["priority"] = "Choose a priority."

    deadline = _deadline(body.get("deadline"), now)
    if isinstance(deadline, str):
        errors["deadline"] = deadline

    if (
        errors
        or pickup is None
        or destination is None
        or not isinstance(quantity, int)
        or not isinstance(priority, str)
    ):
        return None, errors

    return (
        {
            "pickupId": pickup["id"],
            "pickupName": pickup["name"],
            "destinationId": destination["id"],
            "destinationName": destination["name"],
            "liquid": liquid.strip(),
            "quantityMl": quantity,
            "priority": priority,
            "deadline": body["deadline"],
        },
        {},
    )


def canonical_requester_id(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        return str(uuid.UUID(value))
    except ValueError:
        return None


def _quantity(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


def _deadline(value: object, now: datetime) -> str | None:
    if not isinstance(value, str) or not value:
        return "Choose a delivery deadline."
    try:
        deadline = datetime.fromisoformat(value)
    except ValueError:
        return "Choose a delivery deadline."
    current = now.astimezone(deadline.tzinfo) if deadline.tzinfo is not None and now.tzinfo is not None else now
    if deadline.tzinfo is None and now.tzinfo is not None:
        current = now.replace(tzinfo=None)
    if deadline <= current:
        return "Choose a deadline in the future."
    return None
