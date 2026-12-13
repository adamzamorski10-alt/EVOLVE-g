import os
os.environ.setdefault("PLAN_GENERATOR", "v2")

import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from scripts.generate_plan_samples import generate_docs_content
content = generate_docs_content()
print(content[:2000])
print("...")
print(f"Total chars: {len(content)}")
