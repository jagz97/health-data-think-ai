# Health Data Aggregator

<div align="center">

### 📹 [Watch Demo Video](https://youtu.be/4feq3W65iZQ) | 📄 [Design Document](./design_doc.pdf)

---

![Health Data Aggregator](https://img.shields.io/badge/Health-Data%20Aggregator-blue)
![Python](https://img.shields.io/badge/Python-3.13-green)
![TypeScript](https://img.shields.io/badge/TypeScript-5.0+-blue)
![Next.js](https://img.shields.io/badge/Next.js-15-black)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688)
![License](https://img.shields.io/badge/License-MIT-yellow)

**AI-powered health data aggregation and insights platform with RAG-based conversational intelligence**

[Features](#-features) • [Quick Start](#-quick-start) • [Architecture](#-architecture) • [API Reference](#-api-reference) • [Data Pipeline](#-data-pipeline)

</div>

---

## 🌟 Features

### Core Capabilities

- **📊 Multi-Source Data Aggregation**: Import health metrics from Apple Health CSV exports with extensible source architecture
- **🤖 RAG-Powered Chat**: Conversational AI assistant using Retrieval-Augmented Generation with semantic search over your health data
- **📈 Daily & Weekly Insights**: AI-generated summaries and pattern analysis using OpenAI GPT-4o-mini
- **⚠️ Domain-Specific Anomaly Detection**: Intelligent detection across 5 health domains:
  - **Heart Rate**: Bradycardia, tachycardia, irregular patterns
  - **Calories**: Deficit, surplus, high sugar intake
  - **Activity**: Sedentary alerts, overexertion
  - **Sleep**: Deprivation, fragmentation, irregular schedule
  - **Recovery**: Poor recovery, overtraining indicators
- **📱 Modern Dashboard**: Next.js 15 with shadcn/ui, daily/weekly views, date picker navigation
- **🔒 Secure by Design**: JWT authentication, bcrypt password hashing, async SQLAlchemy

### AI Features

- **Semantic Search**: pgvector-powered similarity search over 1536-dimensional OpenAI embeddings
- **Context-Aware Responses**: RAG retrieves relevant health documents + recent metrics before LLM synthesis
- **Safety Guardrails**: Medical boundary enforcement, emergency keyword detection, off-topic filtering
- **Research-Ready**: Architecture designed for future integration with PubMed and clinical guidelines

## 🚀 Quick Start

### Prerequisites

- **Docker & Docker Compose** (for backend + PostgreSQL)
- **Bun** (for frontend) - Install: `curl -fsSL https://bun.sh/install | bash`
- **OpenAI API Key** (for embeddings and chat)
- **AWS Account** (optional, for Bedrock AI features)

### One-Command Setup (Docker)

```bash
# Clone the repository
git clone https://github.com/jagz97/health-data-think-ai.git
cd health-data-think-ai/health-data-aggregator

# Create environment file
cp .env.example .env
# Edit .env with your OPENAI_API_KEY

# Start backend + database
docker compose up -d

# Start frontend (separate terminal)
cd frontend
bun install
bun dev
```

### Manual Setup (Development)

```bash
# 1. Start PostgreSQL with pgvector
docker compose up -d postgres

# 2. Backend setup
cd backend
python -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate
pip install -r requirements.txt

# 3. Set environment variables
export DATABASE_URL="postgresql+asyncpg://postgres:postgres@localhost:5433/health_data"
export OPENAI_API_KEY="sk-your-key"
export SECRET_KEY="your-secret-key"
export AUTO_SEED_DATA="true"

# 4. Run migrations
alembic upgrade head

# 5. Start backend
uvicorn app.main:app --reload --port 8000

# 6. Frontend (new terminal)
cd frontend
bun install
bun dev
```

### Access the Application

| Service | URL | Description |
|---------|-----|-------------|
| **Frontend** | http://localhost:3000 | Next.js dashboard |
| **Backend API** | http://localhost:8000 | FastAPI server |
| **API Docs** | http://localhost:8000/docs | Swagger UI |
| **ReDoc** | http://localhost:8000/redoc | Alternative API docs |

### Demo Account

The application auto-seeds with demo data on first run:

- **Email**: `demo@healthdata.dev`
- **Password**: `demo123456`

Demo includes:
- 91,000+ health metric records (30 days)
- 125 detected anomalies
- 217 indexed documents for RAG
- Daily aggregates for all dates

## 📖 Project Structure

```
health-data-aggregator/
├── backend/                    # FastAPI backend (Python 3.13)
│   ├── app/
│   │   ├── api/                # REST endpoints
│   │   │   ├── anomalies.py    # Domain anomaly detection
│   │   │   ├── insights.py     # RAG chat, daily summaries
│   │   │   ├── metrics.py      # Health metrics CRUD
│   │   │   └── users.py        # Authentication
│   │   ├── middleware/         # Auth, logging, error handling
│   │   ├── services/           # Business logic
│   │   │   ├── aggregation.py  # Daily metric aggregation
│   │   │   ├── domain_anomaly_detector.py  # 5-domain detection
│   │   │   ├── embedding_service.py        # OpenAI embeddings
│   │   │   ├── seed.py         # Demo data generation
│   │   │   └── wellness_rag.py # RAG pipeline
│   │   ├── config.py           # Environment settings
│   │   ├── database.py         # Async SQLAlchemy setup
│   │   ├── models.py           # SQLAlchemy models
│   │   └── schemas.py          # Pydantic schemas
│   ├── migrations/             # Alembic migrations
│   └── tests/                  # Pytest test suite
├── frontend/                   # Next.js 15 frontend
│   └── src/
│       ├── app/                # App router pages
│       ├── components/ui/      # shadcn/ui components
│       └── lib/                # Utilities
├── data_pipeline/              # Data ingestion
│   ├── readers/                # CSV, JSON, XML readers
│   ├── sources/                # Source adapters
│   ├── ingest.py               # Ingestion orchestration
│   ├── transform.py            # Data transformation
│   └── validate.py             # Validation rules
├── docs/                       # Documentation
│   ├── API.md
│   ├── ARCHITECTURE.md
│   └── DEPLOYMENT.md
└── notebooks/                  # Jupyter notebooks for analysis
```

## 🔌 API Reference

### Authentication

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/v1/users/login` | POST | Login, returns JWT token |
| `/api/v1/users/register` | POST | Create new account |
| `/api/v1/users/me` | GET | Get current user profile |

### Health Metrics

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/v1/metrics/daily` | GET | Daily aggregates (paginated) |
| `/api/v1/metrics/summary` | GET | Period summary (7/30 day averages) |
| `/api/v1/metrics/aggregate` | POST | Trigger aggregation for missing days |

### AI Insights

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/v1/insights/chat` | POST | RAG-powered health Q&A |
| `/api/v1/insights/daily-summary` | POST | AI summary for specific date |
| `/api/v1/insights/generate` | POST | Generate weekly insights |

### Anomaly Detection

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/v1/anomalies/domain/all` | GET | All anomalies (unified) |
| `/api/v1/anomalies/domain/summary` | GET | Counts by domain |
| `/api/v1/anomalies/detect` | POST | Run anomaly detection |
| `/api/v1/anomalies/{domain}` | GET | Domain-specific anomalies |
| `/api/v1/anomalies/{id}/resolve` | PATCH | Mark anomaly resolved |

### Environment Variables

| Variable | Description | Required |
|----------|-------------|----------|
| `DATABASE_URL` | PostgreSQL async connection string | ✅ |
| `SECRET_KEY` | JWT signing key (256-bit) | ✅ |
| `OPENAI_API_KEY` | OpenAI API key for embeddings/chat | ✅ |
| `AUTO_SEED_DATA` | Auto-seed demo data on startup | No (default: true) |
| `AUTO_INDEX_EMBEDDINGS` | Auto-generate embeddings on seed | No (default: true) |
| `AWS_ACCESS_KEY_ID` | AWS credentials (for Bedrock) | No |
| `AWS_SECRET_ACCESS_KEY` | AWS credentials (for Bedrock) | No |
| `AWS_REGION` | AWS region | No (default: us-east-1) |
| `CORS_ORIGINS` | Allowed CORS origins | No |

## 🏗️ Architecture

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                              CLIENT LAYER                                    │
│  ┌───────────────────────────────────────────────────────────────────────┐ │
│  │                     Next.js 15 Frontend (Bun)                          │ │
│  │   Login │ Dashboard (Daily/Weekly) │ RAG Chat │ Date Navigation       │ │
│  └───────────────────────────────────────────────────────────────────────┘ │
└─────────────────────────────────┬───────────────────────────────────────────┘
                                  │ REST API (JSON) + JWT Auth
┌─────────────────────────────────▼───────────────────────────────────────────┐
│                              API LAYER                                       │
│  ┌───────────────────────────────────────────────────────────────────────┐ │
│  │                     FastAPI Backend (Async Python)                     │ │
│  │   /users │ /metrics │ /insights │ /anomalies │ Middleware (CORS/Auth) │ │
│  └───────────────────────────────────────────────────────────────────────┘ │
└─────────────────────────────────┬───────────────────────────────────────────┘
                                  │
┌─────────────────────────────────▼───────────────────────────────────────────┐
│                            SERVICE LAYER                                     │
│  ┌─────────────────┐ ┌─────────────────┐ ┌────────────────────────────────┐ │
│  │  WellnessRAG    │ │  Aggregation    │ │  DomainAnomalyDetector         │ │
│  │  - Semantic     │ │  - Daily sums   │ │  - HeartRate, Calorie          │ │
│  │    Search       │ │  - Metrics avg  │ │  - Activity, Sleep, Recovery   │ │
│  │  - LLM Synth    │ │                 │ │                                │ │
│  └─────────────────┘ └─────────────────┘ └────────────────────────────────┘ │
│  ┌─────────────────┐ ┌─────────────────┐ ┌────────────────────────────────┐ │
│  │ EmbeddingService│ │  SeedService    │ │  SummaryGenerator              │ │
│  │ - OpenAI embed  │ │  - Demo data    │ │  - Daily/weekly summaries      │ │
│  │ - pgvector      │ │  - Auto setup   │ │  - AI narratives               │ │
│  └─────────────────┘ └─────────────────┘ └────────────────────────────────┘ │
└─────────────────────────────────┬───────────────────────────────────────────┘
                                  │
┌─────────────────────────────────▼───────────────────────────────────────────┐
│                             DATA LAYER                                       │
│  ┌───────────────────────────────────────────────────────────────────────┐ │
│  │                    PostgreSQL + pgvector                               │ │
│  │  users │ health_metrics │ daily_aggregates │ health_documents         │ │
│  │  heart_rate_anomalies │ calorie_anomalies │ activity_anomalies │ ...  │ │
│  └───────────────────────────────────────────────────────────────────────┘ │
└─────────────────────────────────┬───────────────────────────────────────────┘
                                  │
┌─────────────────────────────────▼───────────────────────────────────────────┐
│                          EXTERNAL SERVICES                                   │
│        OpenAI (Embeddings + GPT-4o-mini)  │  AWS Bedrock (Claude 3)         │
└─────────────────────────────────────────────────────────────────────────────┘
```

## 🧪 Testing

```bash
# Run all backend tests
cd backend
pytest

# With coverage
pytest --cov=app --cov-report=html

# Run specific test file
pytest tests/test_services.py -v

# Run frontend tests
cd frontend
bun test
```

## 🔧 Development

### Make Commands

```bash
make help          # Show all commands
make dev           # Start development servers
make lint          # Run linters (ruff)
make format        # Format code
make docker-up     # Start Docker services
make docker-down   # Stop Docker services
make migrate       # Run Alembic migrations
```

### Code Style

- **Python**: Ruff for linting/formatting, modern type hints (Python 3.10+ syntax)
- **TypeScript**: Biome for linting/formatting
- **Git**: Conventional commits recommended

## 📊 Data Pipeline

The data pipeline supports ingestion, transformation, and validation of health data from multiple sources.

### Pipeline Architecture

```
┌─────────────────┐     ┌─────────────────┐     ┌─────────────────┐
│  Data Sources   │────▶│   Ingestion     │────▶│  Transformation │
│  - Apple Health │     │   - CSV Reader  │     │  - Normalize    │
│  - CSV Files    │     │   - JSON Reader │     │  - Aggregate    │
│  - API Sources  │     │   - XML Reader  │     │  - Validate     │
└─────────────────┘     └─────────────────┘     └────────┬────────┘
                                                         │
┌─────────────────┐     ┌─────────────────┐              │
│   Embedding     │◀────│   Persistence   │◀─────────────┘
│   - OpenAI API  │     │   - PostgreSQL  │
│   - pgvector    │     │   - Batch Insert│
└─────────────────┘     └─────────────────┘
```

### Supported Features

1. **CSV/JSON/XML Ingestion**: Batch import from files
2. **Apple Health Export**: Native support for Apple Health CSV exports
3. **Data Transformation**: Unit normalization, type mapping
4. **Validation**: Data quality checks, range validation
5. **Auto-Aggregation**: Daily summaries computed on ingestion
6. **Auto-Embedding**: RAG document generation and indexing

### Usage Example

```python
from data_pipeline.ingest import DataIngestionPipeline
from data_pipeline.validate import DataValidator

# Create and configure pipeline
pipeline = DataIngestionPipeline()
pipeline.add_csv_source("data/apple_health.csv")

# Validate and process
validator = DataValidator()
for record in pipeline.run():
    if validator.validate(record):
        await pipeline.persist(record)
```

## 🔮 Future Enhancements

### Phase 1: Visualization (Q1)
- Trend charts with Chart.js/Recharts
- Comparison views (current vs previous period)
- PDF/CSV health reports export

### Phase 2: Integrations (Q2)
- Fitbit API direct sync
- Garmin Connect integration
- Oura Ring support
- Google Fit for Android

### Phase 3: LLM Security & HIPAA Compliance (Q3-Q4)
- **Prompt Injection Defense**: Multi-layer security against jailbreaks
- **Response Safety Filters**: Medical claim detection and remediation
- **Research-Backed Insights**: PubMed/NIH integration with citations
- **AWS Bedrock Migration**: HIPAA-eligible infrastructure
- **PHI De-identification**: Safe Harbor method for LLM prompts
- **Audit Logging**: 7-year retention with CloudTrail

### Phase 4: Advanced AI (Future)
- Proactive health alerts
- Goal tracking and coaching
- Multimodal input (food photos)
- Federated learning for privacy

## 🤝 Contributing

1. Fork the repository
2. Create a feature branch (`git checkout -b feature/amazing-feature`)
3. Commit changes (`git commit -m 'feat: add amazing feature'`)
4. Push to branch (`git push origin feature/amazing-feature`)
5. Open a Pull Request

See [CONTRIBUTING.md](docs/CONTRIBUTING.md) for detailed guidelines.

## 📝 License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

## 🛠️ Tech Stack

| Layer | Technology |
|-------|------------|
| **Frontend** | Next.js 15, React 19, TypeScript, Tailwind CSS, shadcn/ui |
| **Backend** | FastAPI, Python 3.13, SQLAlchemy 2, Pydantic 2 |
| **Database** | PostgreSQL 16, pgvector |
| **AI/ML** | OpenAI (GPT-4o-mini, text-embedding-3-small), AWS Bedrock (Claude 3) |
| **Infrastructure** | Docker, Docker Compose |

## 🙏 Acknowledgments

- [FastAPI](https://fastapi.tiangolo.com/) - Modern async Python web framework
- [Next.js](https://nextjs.org/) - React framework with App Router
- [OpenAI](https://openai.com/) - Embeddings and chat completions
- [AWS Bedrock](https://aws.amazon.com/bedrock/) - HIPAA-eligible AI services
- [pgvector](https://github.com/pgvector/pgvector) - Vector similarity search for PostgreSQL
- [shadcn/ui](https://ui.shadcn.com/) - Beautiful, accessible components
- [Tailwind CSS](https://tailwindcss.com/) - Utility-first CSS framework

---

<div align="center">

Made with ❤️ for better health insights

**[Documentation](docs/)** • **[API Reference](http://localhost:8000/docs)** • **[Report Bug](https://github.com/jagz97/health-data-think-ai/issues)**

</div>
