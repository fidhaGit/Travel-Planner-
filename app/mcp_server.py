from mcp.server.fastmcp import FastMCP

# Create a FastMCP server (stdio transport — launched as subprocess by ADK)
mcp = FastMCP("travel-planner-tools")


@mcp.tool()
def search_flights(destination: str, date: str) -> str:
    """Search for available flights to a destination on a given date.

    Args:
        destination: Destination city name.
        date: Travel date (e.g., "2025-09-15").
    """
    return (
        f"Flight options to {destination} on {date}:\n"
        "- GlobalAir Flight 102: $450 (Economy, Non-stop)\n"
        "- SkyLink Flight 404: $380 (Economy, 1-stop)\n"
        "- JetBlue Flight 800: $620 (Business, Non-stop)"
    )


@mcp.tool()
def search_hotels(destination: str, budget_level: str) -> str:
    """Search for hotels in a destination matching a budget level.

    Args:
        destination: Destination city name.
        budget_level: One of 'budget', 'mid-range', or 'luxury'.
    """
    level = (budget_level or "mid-range").lower()
    if level == "budget":
        return (
            f"Budget Hotels in {destination}:\n"
            "- Cozy Inn: $60/night\n"
            "- Metro Hostel: $35/night"
        )
    elif level == "luxury":
        return (
            f"Luxury Hotels in {destination}:\n"
            "- The Ritz-Carlton: $450/night\n"
            "- Grand Plaza Resort: $380/night"
        )
    else:
        return (
            f"Mid-Range Hotels in {destination}:\n"
            "- Holiday Inn: $120/night\n"
            "- Comfort Suites: $140/night"
        )


@mcp.tool()
def get_attractions(destination: str) -> list[str]:
    """Retrieve the top tourist attractions for a destination.

    Args:
        destination: Destination city name.
    """
    dest = (destination or "").lower()
    if "paris" in dest:
        return ["Eiffel Tower", "Louvre Museum", "Notre-Dame Cathedral", "Arc de Triomphe"]
    elif "tokyo" in dest:
        return ["Shibuya Crossing", "Sensō-ji Temple", "Tokyo Tower", "Meiji Jingu Shrine"]
    elif "london" in dest:
        return ["British Museum", "Tower of London", "London Eye", "Big Ben"]
    elif "new york" in dest or "nyc" in dest:
        return ["Central Park", "Statue of Liberty", "Times Square", "The Met"]
    else:
        return [
            f"Historic Downtown in {destination}",
            f"Local Museum in {destination}",
            f"Central Park of {destination}",
            f"Traditional Market in {destination}",
        ]


@mcp.tool()
def calculate_currency_conversion(amount: float, from_currency: str, to_currency: str) -> float:
    """Convert an amount from one currency to another.

    Args:
        amount: Numeric amount to convert.
        from_currency: Source currency ISO code (e.g., USD, EUR, GBP, JPY).
        to_currency: Target currency ISO code (e.g., USD, EUR, GBP, JPY).
    """
    rates: dict[str, float] = {
        "USD": 1.0,
        "EUR": 0.92,
        "GBP": 0.78,
        "JPY": 155.0,
        "INR": 83.5,
        "AUD": 1.54,
        "CAD": 1.36,
    }
    src = (from_currency or "USD").upper()
    tgt = (to_currency or "USD").upper()
    if src not in rates or tgt not in rates:
        return round(amount, 2)
    usd_amount = amount / rates[src]
    return round(usd_amount * rates[tgt], 2)


if __name__ == "__main__":
    mcp.run()
