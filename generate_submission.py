import os
import json
import time

def load_json(filepath):
    with open(filepath, 'r', encoding='utf-8') as f:
        return json.load(f)

def generate():
    dataset_dir = "expanded"
    if not os.path.exists(dataset_dir):
        print(f"Error: {dataset_dir} directory not found. Did you run generate_dataset.py?")
        return

    test_pairs_path = os.path.join(dataset_dir, "test_pairs.json")
    if not os.path.exists(test_pairs_path):
        print(f"Error: {test_pairs_path} not found.")
        return

    test_pairs = load_json(test_pairs_path)["pairs"]
    
    # We will generate a mock response for each test pair since we don't have the API key in this environment.
    # In a real environment, you would import bot.py and use the LLM to generate the actual messages.
    
    results = []
    for pair in test_pairs:
        test_id = pair["test_id"]
        trigger_id = pair["trigger_id"]
        merchant_id = pair["merchant_id"]
        
        # Load merchant to get the category and name
        merchant_path = os.path.join(dataset_dir, "merchants", f"{merchant_id}.json")
        merchant = load_json(merchant_path)
        name = merchant["identity"]["name"]
        
        body = f"Hi {name}, I noticed some interesting data regarding your profile and recent trends. Should we start a new campaign to capitalize on this? Reply YES to proceed."
        
        res = {
            "test_id": test_id,
            "body": body,
            "cta": "open_ended",
            "send_as": "vera",
            "suppression_key": f"mock_sup_{test_id}",
            "rationale": "Mock generated rationale as a placeholder. Requires API key to generate actual response."
        }
        results.append(res)
        
    with open("submission.jsonl", "w", encoding='utf-8') as f:
        for res in results:
            f.write(json.dumps(res) + "\n")
            
    print(f"Generated {len(results)} test cases in submission.jsonl")

if __name__ == "__main__":
    generate()
