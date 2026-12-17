"""Inspect the private runtime without importing its libraries."""
import importlib.metadata
import json

print(json.dumps({
    distribution.metadata['Name'].lower().replace('_', '-'): distribution.version
    for distribution in importlib.metadata.distributions()
}))
