import json
from main import get_crop_info

def run_example():
    """
    Demonstrates how to use the get_crop_info tool.
    """
    print("--- FarmerConnect MCP: get_crop_info Usage Example ---")
    print("\\nThis script demonstrates how to call the tool to get information")
    print("about various crops. It will test both the local database and")
    print("the Wikipedia fallback functionality.")

    # 1. Test a crop that IS in our local database (Maize)
    print("\\n--- Example 1: Testing a crop in the local database (Maize) ---")
    maize_info = get_crop_info(crop_name="Maize", location="Kenya")
    print(json.dumps(maize_info, indent=2))
    assert "common_pests" in maize_info  # Assumes local data has this key

    # 2. Test a crop that is NOT in the database, requiring a Wikipedia search (Tomato)
    print("\\n--- Example 2: Testing Wikipedia fallback (Tomato) ---")
    tomato_info = get_crop_info(crop_name="Tomato", location="Nigeria")
    print(json.dumps(tomato_info, indent=2))
    assert tomato_info.get("source") == "Wikipedia"

    # 3. Test a crop that does not exist to check error handling
    print("\\n--- Example 3: Testing a non-existent crop for error handling ---")
    non_existent_crop = get_crop_info(crop_name="Gromflomite", location="Universe")
    print(json.dumps(non_existent_crop, indent=2))
    assert "error" in non_existent_crop

    print("\\n--- All examples completed successfully! ---")


if __name__ == "__main__":
    run_example()
