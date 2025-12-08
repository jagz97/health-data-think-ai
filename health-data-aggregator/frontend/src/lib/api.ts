/**
 * API client for backend communication
 */

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export interface LoginCredentials {
  email: string;
  password: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
}

export interface UserResponse {
  id: string;
  email: string;
  full_name: string | null;
  is_active: boolean;
  created_at: string;
}

export interface ApiError {
  detail: string;
}

// Health metrics types
export interface MetricsSummary {
  period_days: number;
  average_steps: number | null;
  average_heart_rate: number | null;
  average_sleep_minutes: number | null;
  average_calories: number | null;
  days_with_data: number;
}

export interface DailyAggregate {
  id: string;
  user_id: string;
  date: string;
  total_steps: number | null;
  avg_heart_rate: number | null;
  min_heart_rate: number | null;
  max_heart_rate: number | null;
  total_sleep_minutes: number | null;
  deep_sleep_minutes: number | null;
  rem_sleep_minutes: number | null;
  light_sleep_minutes: number | null;
  calories_burned: number | null;
  active_minutes: number | null;
  weight: number | null;
  body_fat_percentage: number | null;
  hrv: number | null;
  spo2: number | null;
  stress_score: number | null;
  sources_used: string[];
}

export interface AnomalyResponse {
  id: string;
  domain: string;
  metric_type: string;
  anomaly_type: string | null;
  severity: "low" | "medium" | "high" | null;
  value: number | null;
  expected_value: number | null;
  z_score: number | null;
  description: string | null;
  ai_explanation: string | null;
  detected_at: string;
  is_resolved: boolean;
  context: Record<string, unknown> | null;
}

export interface InsightsGenerateResponse {
  insights: string;
  period: {
    start: string;
    end: string;
    days: number;
  };
  anomalies_analyzed: number;
}

export interface DailySummaryResponse {
  date: string;
  date_label: string;
  weekday: string;
  summary: string;
  metrics: {
    steps: number | null;
    avg_heart_rate: number | null;
    sleep_hours: number | null;
    calories_burned: number | null;
    active_minutes: number | null;
  } | null;
  anomalies_count: number;
}

export interface ChatMessage {
  role: "user" | "assistant";
  content: string;
}

export interface ChatRequest {
  message: string;
  context?: ChatMessage[];
}

export interface ChatResponse {
  response: string;
  sources: Array<{ type?: string; date?: string; [key: string]: unknown }>;
  confidence: number | null;
}

class ApiClient {
  private baseUrl: string;

  constructor(baseUrl: string) {
    this.baseUrl = baseUrl;
  }

  private getAuthHeaders(): HeadersInit {
    const token = typeof window !== "undefined" ? localStorage.getItem("access_token") : null;
    const headers: HeadersInit = {
      "Content-Type": "application/json",
    };
    if (token) {
      headers["Authorization"] = `Bearer ${token}`;
    }
    return headers;
  }

  async login(credentials: LoginCredentials): Promise<TokenResponse> {
    const response = await fetch(`${this.baseUrl}/api/v1/users/login`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify(credentials),
    });

    if (!response.ok) {
      const error: ApiError = await response.json();
      throw new Error(error.detail || "Login failed");
    }

    const data: TokenResponse = await response.json();
    
    // Store token in localStorage
    if (typeof window !== "undefined") {
      localStorage.setItem("access_token", data.access_token);
    }

    return data;
  }

  async getCurrentUser(): Promise<UserResponse> {
    const response = await fetch(`${this.baseUrl}/api/v1/users/me`, {
      method: "GET",
      headers: this.getAuthHeaders(),
    });

    if (!response.ok) {
      const error: ApiError = await response.json();
      throw new Error(error.detail || "Failed to get user");
    }

    return response.json();
  }

  logout(): void {
    if (typeof window !== "undefined") {
      localStorage.removeItem("access_token");
    }
  }

  isAuthenticated(): boolean {
    if (typeof window === "undefined") return false;
    return !!localStorage.getItem("access_token");
  }

  getToken(): string | null {
    if (typeof window === "undefined") return null;
    return localStorage.getItem("access_token");
  }

  async getMetricsSummary(days: number = 7): Promise<MetricsSummary> {
    const response = await fetch(`${this.baseUrl}/api/v1/metrics/summary?days=${days}`, {
      method: "GET",
      headers: this.getAuthHeaders(),
    });

    if (!response.ok) {
      const error: ApiError = await response.json();
      throw new Error(error.detail || "Failed to get metrics summary");
    }

    return response.json();
  }

  async getDailyAggregates(startDate?: string, endDate?: string): Promise<DailyAggregate[]> {
    const params = new URLSearchParams();
    if (startDate) params.append("start_date", startDate);
    if (endDate) params.append("end_date", endDate);
    
    const response = await fetch(`${this.baseUrl}/api/v1/metrics/daily?${params}`, {
      method: "GET",
      headers: this.getAuthHeaders(),
    });

    if (!response.ok) {
      const error: ApiError = await response.json();
      throw new Error(error.detail || "Failed to get daily aggregates");
    }

    return response.json();
  }

  async getAnomalies(options?: { 
    days?: number; 
    startDate?: string; 
    endDate?: string; 
    severity?: string;
    limit?: number;
  }): Promise<AnomalyResponse[]> {
    const params = new URLSearchParams();
    if (options?.days) params.append("days", options.days.toString());
    if (options?.startDate) params.append("start_date", options.startDate);
    if (options?.endDate) params.append("end_date", options.endDate);
    if (options?.severity) params.append("severity", options.severity);
    if (options?.limit) params.append("limit", options.limit.toString());
    
    const response = await fetch(`${this.baseUrl}/api/v1/anomalies/domain/all?${params}`, {
      method: "GET",
      headers: this.getAuthHeaders(),
    });

    if (!response.ok) {
      const error: ApiError = await response.json();
      throw new Error(error.detail || "Failed to get anomalies");
    }

    return response.json();
  }

  async generateInsights(days: number = 7): Promise<InsightsGenerateResponse> {
    const response = await fetch(`${this.baseUrl}/api/v1/insights/generate?days=${days}`, {
      method: "POST",
      headers: this.getAuthHeaders(),
    });

    if (!response.ok) {
      const error: ApiError = await response.json();
      throw new Error(error.detail || "Failed to generate insights");
    }

    return response.json();
  }

  async generateDailySummary(date: string): Promise<DailySummaryResponse> {
    const response = await fetch(`${this.baseUrl}/api/v1/insights/daily-summary?date=${date}`, {
      method: "POST",
      headers: this.getAuthHeaders(),
    });

    if (!response.ok) {
      const error: ApiError = await response.json();
      throw new Error(error.detail || "Failed to generate daily summary");
    }

    return response.json();
  }

  async chat(message: string, context?: ChatMessage[]): Promise<ChatResponse> {
    const response = await fetch(`${this.baseUrl}/api/v1/insights/chat`, {
      method: "POST",
      headers: this.getAuthHeaders(),
      body: JSON.stringify({ message, context: context || [] }),
    });

    if (!response.ok) {
      const error: ApiError = await response.json();
      throw new Error(error.detail || "Failed to get chat response");
    }

    return response.json();
  }
}

export const api = new ApiClient(API_BASE_URL);
