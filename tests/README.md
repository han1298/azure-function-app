# Test Documentation for ALDAR AICompanion Indexing Function App

## Overview

This document provides information about the test suite for the ALDAR AICompanion Indexing Function App. The test suite is designed to ensure the reliability and correctness of the application by testing individual components (unit tests) and the integration of these components (integration tests).

## Test Structure

The test suite is organized as follows:

```
tests/
├── __init__.py
├── conftest.py       # Common test fixtures and configuration
├── pytest.ini        # pytest configuration
├── README.md         # This documentation file
├── unit/             # Unit tests for individual modules
│   ├── __init__.py
│   ├── test_config.py
│   ├── test_document_intelligence.py
│   ├── test_embedding.py
│   ├── test_graph.py
│   ├── test_indexing.py
│   └── test_storage.py
└── integration/      # Integration tests for the application
    ├── __init__.py
    └── test_function_app.py
```

## Test Coverage

The test suite aims to achieve at least 80% code coverage across the application. The following modules are covered by unit tests:

- `app.config`: Configuration management
- `app.graph`: Microsoft Graph API interactions
- `app.storage`: Azure Blob Storage operations
- `app.document_intelligence`: Document analysis and extraction
- `app.embedding`: OpenAI embedding generation
- `app.indexing`: Azure AI Search index management

Integration tests cover the main application flow in `function_app.py`, specifically the `delta_sync` function.

## Running Tests

### Prerequisites

Before running the tests, ensure you have installed the required dependencies:

```bash
pip install pytest pytest-cov
```

### Running All Tests

To run all tests with coverage reporting:

```bash
pytest --cov=app --cov=function_app tests/
```

### Running Specific Tests

To run only unit tests:

```bash
pytest tests/unit/
```

To run only integration tests:

```bash
pytest tests/integration/
```

To run a specific test file:

```bash
pytest tests/unit/test_config.py
```

### Generating Coverage Reports

To generate a detailed HTML coverage report:

```bash
pytest --cov=app --cov=function_app --cov-report=html tests/
```

This will create a `htmlcov` directory with an HTML report that you can open in a web browser.

## Test Fixtures

The test suite uses several fixtures defined in `conftest.py` to mock external dependencies:

- `mock_env_vars`: Mocks environment variables
- `mock_blob_client`: Mocks Azure Blob Service Client
- `mock_search_client`: Mocks Azure AI Search Client
- `mock_openai_client`: Mocks Azure OpenAI Client
- `mock_document_intelligence_client`: Mocks Azure Document Intelligence Client

These fixtures allow tests to run without actual external service connections.

## Adding New Tests

When adding new functionality to the application, follow these guidelines for adding tests:

1. Create unit tests for new modules or functions in the appropriate test file under `tests/unit/`
2. Update integration tests if the main application flow changes
3. Ensure that new tests maintain or improve the overall code coverage

## Continuous Integration

The test suite is designed to be run as part of a CI/CD pipeline. The configuration in `pytest.ini` ensures consistent test execution across different environments.