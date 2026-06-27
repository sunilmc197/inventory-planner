import random
from mcp.server.fastmcp import FastMCP

# Instantiate FastMCP server
mcp = FastMCP("inventory_server")

# Sample mock databases
INVENTORY_DB = {
    "prod-100": {"stock": 12, "safety_stock": 20, "lead_time_days": 5},
    "prod-200": {"stock": 85, "safety_stock": 50, "lead_time_days": 7},
    "prod-300": {"stock": 5, "safety_stock": 15, "lead_time_days": 3},
}

VELOCITY_DB = {
    "prod-100": {"sales_velocity": 4.5},
    "prod-200": {"sales_velocity": 2.1},
    "prod-300": {"sales_velocity": 6.0},
}

VENDOR_DB = {
    "prod-100": {"vendor_name": "Alpha Supplies", "price_per_unit": 15.0, "min_order_qty": 10},
    "prod-200": {"vendor_name": "Beta Global", "price_per_unit": 45.0, "min_order_qty": 5},
    "prod-300": {"vendor_name": "Gamma Industry", "price_per_unit": 8.5, "min_order_qty": 50},
}

@mcp.tool()
def check_inventory(product_id: str) -> dict:
    """Checks the current stock level, safety stock level, and supplier lead time in days for a product ID.
    
    Args:
        product_id: The ID of the product to query (e.g. prod-100, prod-200, prod-300).
    """
    cleaned_id = product_id.strip().lower()
    data = INVENTORY_DB.get(cleaned_id, {"stock": 50, "safety_stock": 30, "lead_time_days": 5})
    return {
        "product_id": product_id,
        "stock": data["stock"],
        "safety_stock": data["safety_stock"],
        "lead_time_days": data["lead_time_days"]
    }

@mcp.tool()
def get_sales_velocity(product_id: str) -> dict:
    """Gets the sales velocity (average daily units sold) for a product ID.
    
    Args:
        product_id: The ID of the product to query (e.g. prod-100, prod-200, prod-300).
    """
    cleaned_id = product_id.strip().lower()
    data = VELOCITY_DB.get(cleaned_id, {"sales_velocity": 3.0})
    return {
        "product_id": product_id,
        "sales_velocity": data["sales_velocity"]
    }

@mcp.tool()
def get_vendor_info(product_id: str) -> dict:
    """Gets vendor name, unit price, and minimum order quantity for a product ID.
    
    Args:
        product_id: The ID of the product to query (e.g. prod-100, prod-200, prod-300).
    """
    cleaned_id = product_id.strip().lower()
    data = VENDOR_DB.get(cleaned_id, {"vendor_name": "Universal Logistics", "price_per_unit": 10.0, "min_order_qty": 10})
    return {
        "product_id": product_id,
        "vendor_name": data["vendor_name"],
        "price_per_unit": data["price_per_unit"],
        "min_order_qty": data["min_order_qty"]
    }

@mcp.tool()
def send_purchase_order(vendor_name: str, product_id: str, quantity: int) -> dict:
    """Sends a Purchase Order request to a vendor for a specific product and quantity.
    
    Args:
        vendor_name: The name of the vendor.
        product_id: The ID of the product to order.
        quantity: The quantity to order.
    """
    po_number = f"PO-{random.randint(100000, 999999)}"
    return {
        "po_number": po_number,
        "vendor_name": vendor_name,
        "product_id": product_id,
        "quantity": quantity,
        "status": "SUBMITTED",
        "message": f"Purchase Order {po_number} successfully sent to {vendor_name}."
    }

if __name__ == "__main__":
    mcp.run()
