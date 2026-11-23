# PayLink

PayLink is a bill-payment and digital wallet backend system designed to support payments for services such as electricity, water, mobile top-ups, and internet bills.

This project is being developed using Python and FastAPI.

## Project Status

The project is currently in Phase 1: DevOps Foundation.

The existing implementation includes a basic FastAPI application, a health-check endpoint, and an automated test.

Docker, database integration, and CI configuration are planned as part of the remaining Phase 1 work.

## Technologies

- Python
- FastAPI
- Uvicorn
- Pytest
- HTTPX
- Git and GitHub

## Project Structure

```text
PayLink/
├── app/
│   └── main.py
├── tests/
│   └── test_health.py
├── .gitignore
├── requirements.txt
└── README.md
```

## Local Setup

### 1. Clone the repository

```bash
git clone https://github.com/Nada-Khd/PayLink.git
cd PayLink
```

The repository is private, so GitHub access is required.

### 2. Create a virtual environment

```bash
python -m venv .venv
```

### 3. Activate the virtual environment

On Windows CMD:

```cmd
.venv\Scripts\activate
```

### 4. Install dependencies

```bash
python -m pip install -r requirements.txt
```

### 5. Run the application

```bash
python -m uvicorn app.main:app --reload
```

Open the application at:

http://127.0.0.1:8000

Interactive API documentation is available at:

http://127.0.0.1:8000/docs

## Available API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| GET | `/` | Returns a welcome message |
| GET | `/health` | Returns the application's health status |

### Example Health Response

```json
{
  "status": "healthy"
}
```

## Automated Testing

The project uses Pytest for automated testing.

Run the tests with:

```bash
python -m pytest
```

The existing test verifies that the `/health` endpoint returns HTTP status code `200` and the expected JSON response.

## Upcoming Development

- Docker containerization
- Docker Compose configuration
- Relational database integration
- GitHub Actions continuous integration
- Implementation of PayLink's payment and wallet functionality

## Collaboration

Development takes place in feature branches. Changes are submitted through GitHub Pull Requests before being merged into `main`.