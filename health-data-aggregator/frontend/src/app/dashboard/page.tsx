"use client"

import { useState, useEffect, useRef } from "react"
import { useRouter } from "next/navigation"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { Input } from "@/components/ui/input"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { useToast } from "@/components/ui/toast"
import { api, DailyAggregate, AnomalyResponse, MetricsSummary, DailySummaryResponse, ChatMessage } from "@/lib/api"

interface Message {
  id: number
  text: string
  sender: "user" | "ai"
  timestamp: Date
  sources?: Array<{ type?: string; date?: string; [key: string]: unknown }>
}

export default function DashboardPage() {
  const router = useRouter()
  const messagesEndRef = useRef<HTMLDivElement>(null)
  const { addToast } = useToast()
  
  // View mode: daily or weekly
  const [viewMode, setViewMode] = useState<"daily" | "weekly">("daily")
  
  // Selected date for daily view (default to yesterday)
  const [selectedDate, setSelectedDate] = useState<string>(() => {
    const yesterday = new Date()
    yesterday.setDate(yesterday.getDate() - 1)
    return yesterday.toISOString().split("T")[0]
  })
  
  // Loading and data states
  const [isLoading, setIsLoading] = useState(true)
  const [dailyData, setDailyData] = useState<DailyAggregate | null>(null)
  const [dailySummary, setDailySummary] = useState<DailySummaryResponse | null>(null)
  const [weeklySummary, setWeeklySummary] = useState<MetricsSummary | null>(null)
  const [anomalies, setAnomalies] = useState<AnomalyResponse[]>([])
  const [showAllAnomalies, setShowAllAnomalies] = useState(false)
  const [insights, setInsights] = useState<string>("")
  const [userName, setUserName] = useState<string>("")
  
  // Chat state
  const [messages, setMessages] = useState<Message[]>([
    {
      id: 1,
      text: "Hello! I can help you understand your health data. Ask me anything about your metrics, sleep, activity, or nutrition!",
      sender: "ai",
      timestamp: new Date()
    }
  ])
  const [inputMessage, setInputMessage] = useState("")
  const [isChatLoading, setIsChatLoading] = useState(false)

  // Get greeting based on time of day
  const getGreeting = () => {
    const hour = new Date().getHours()
    if (hour < 12) return "Good Morning"
    if (hour < 17) return "Good Afternoon"
    return "Good Evening"
  }

  // Get max date (today) for date picker
  const getMaxDate = () => {
    return new Date().toISOString().split("T")[0]
  }

  // Parse date string as local date (avoids timezone issues with YYYY-MM-DD format)
  const parseLocalDate = (dateStr: string) => {
    const [year, month, day] = dateStr.split("-").map(Number)
    return new Date(year, month - 1, day)
  }

  // Format chat message with markdown-style formatting
  const formatChatMessage = (text: string) => {
    // Split by lines first to handle mixed content
    const lines = text.split('\n')
    const elements: React.ReactNode[] = []
    let currentParagraph: string[] = []
    
    const flushParagraph = () => {
      if (currentParagraph.length > 0) {
        const text = currentParagraph.join(' ').trim()
        if (text) {
          elements.push(
            <p key={elements.length} className="text-sm mb-2">
              {formatInlineText(text)}
            </p>
          )
        }
        currentParagraph = []
      }
    }
    
    // Format inline text (bold, etc.)
    const formatInlineText = (text: string): React.ReactNode => {
      const parts = text.split(/(\*\*[^*]+\*\*)/)
      return parts.map((part, i) => {
        if (part.startsWith('**') && part.endsWith('**')) {
          return <strong key={i}>{part.slice(2, -2)}</strong>
        }
        return part
      })
    }
    
    lines.forEach((line, idx) => {
      const trimmedLine = line.trim()
      
      // Empty line - flush paragraph
      if (!trimmedLine) {
        flushParagraph()
        return
      }
      
      // Headers (### Header)
      const headerMatch = trimmedLine.match(/^(#{1,3})\s+(.+)$/)
      if (headerMatch) {
        flushParagraph()
        const level = headerMatch[1].length
        const headerText = headerMatch[2]
        elements.push(
          <p key={elements.length} className={`font-semibold ${level === 1 ? 'text-base' : 'text-sm'} mt-3 mb-1`}>
            {formatInlineText(headerText)}
          </p>
        )
        return
      }
      
      // Numbered items with bold title (1. **Title**: content or 1. **Title**)
      const numberedBoldMatch = trimmedLine.match(/^(\d+)\.\s*\*\*([^*]+)\*\*:?\s*(.*)$/)
      if (numberedBoldMatch) {
        flushParagraph()
        const [, num, title, content] = numberedBoldMatch
        elements.push(
          <div key={elements.length} className="mb-2 pl-2 border-l-2 border-emerald-500/30">
            <p className="font-medium text-sm">{num}. {title}</p>
            {content.trim() && <p className="text-sm opacity-90 mt-0.5">{formatInlineText(content.trim())}</p>}
          </div>
        )
        return
      }
      
      // Regular numbered items (1. content)
      const numberedMatch = trimmedLine.match(/^(\d+)\.\s+(.+)$/)
      if (numberedMatch) {
        flushParagraph()
        const [, num, content] = numberedMatch
        elements.push(
          <p key={elements.length} className="text-sm mb-1 pl-2">
            <span className="font-medium">{num}.</span> {formatInlineText(content)}
          </p>
        )
        return
      }
      
      // Bullet points
      if (trimmedLine.match(/^[-•*]\s/)) {
        flushParagraph()
        const content = trimmedLine.replace(/^[-•*]\s+/, '')
        elements.push(
          <p key={elements.length} className="text-sm mb-1 pl-4 relative before:content-['•'] before:absolute before:left-1">
            {formatInlineText(content)}
          </p>
        )
        return
      }
      
      // Regular text - add to paragraph
      currentParagraph.push(trimmedLine)
    })
    
    // Flush remaining paragraph
    flushParagraph()
    
    return elements.length > 0 ? elements : <p className="text-sm">{text}</p>
  }

  // Handle date change
  const handleDateChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    setSelectedDate(e.target.value)
  }

  // Auth check and fetch data on mount
  useEffect(() => {
    if (!api.isAuthenticated()) {
      router.push("/")
      return
    }

    fetchDashboardData()
  }, [router])

  // Refetch when view mode or selected date changes
  useEffect(() => {
    if (!isLoading && api.isAuthenticated()) {
      setShowAllAnomalies(false) // Reset show all when view changes
      fetchDashboardData()
    }
  }, [viewMode, selectedDate])

  const fetchDashboardData = async () => {
    try {
      setIsLoading(true)
      
      // Get user info
      const user = await api.getCurrentUser()
      setUserName(user.full_name || user.email.split("@")[0])

      if (viewMode === "daily") {
        // Fetch daily data for selected date using new daily summary endpoint
        const [dailySummaryData, anomaliesData] = await Promise.all([
          api.generateDailySummary(selectedDate),
          api.getAnomalies({ startDate: selectedDate, endDate: selectedDate, limit: 100 }),
        ])

        setDailySummary(dailySummaryData)
        setDailyData(null) // Clear old daily data
        setAnomalies(anomaliesData)
        setInsights(dailySummaryData.summary)
      } else {
        // Fetch weekly data
        const [metricsSummary, anomaliesData, insightsData] = await Promise.all([
          api.getMetricsSummary(7),
          api.getAnomalies({ days: 7, limit: 100 }),
          api.generateInsights(7),
        ])

        setWeeklySummary(metricsSummary)
        setDailySummary(null) // Clear daily summary
        setAnomalies(anomaliesData)
        setInsights(insightsData.insights)
      }
    } catch (err) {
      const errorMessage = err instanceof Error ? err.message : "Failed to load dashboard"
      addToast({
        title: "Error loading data",
        description: errorMessage,
        variant: "destructive",
      })
    } finally {
      setIsLoading(false)
    }
  }

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" })
  }, [messages])

  const handleSendMessage = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!inputMessage.trim() || isChatLoading) return

    const userMessage: Message = {
      id: Date.now(),
      text: inputMessage,
      sender: "user",
      timestamp: new Date()
    }
    setMessages(prev => [...prev, userMessage])
    setInputMessage("")
    setIsChatLoading(true)

    try {
      // Build context from recent messages (last 10 messages for context)
      const recentMessages = messages.slice(-10)
      const context: ChatMessage[] = recentMessages.map(msg => ({
        role: msg.sender === "user" ? "user" : "assistant",
        content: msg.text
      }))

      const response = await api.chat(inputMessage, context)
      
      const aiResponse: Message = {
        id: Date.now(),
        text: response.response,
        sender: "ai",
        timestamp: new Date(),
        sources: response.sources
      }
      setMessages(prev => [...prev, aiResponse])
    } catch (err) {
      const errorMessage = err instanceof Error ? err.message : "Failed to get response"
      const errorResponse: Message = {
        id: Date.now(),
        text: `Sorry, I couldn't process your question. ${errorMessage}`,
        sender: "ai",
        timestamp: new Date()
      }
      setMessages(prev => [...prev, errorResponse])
      addToast({
        title: "Chat Error",
        description: errorMessage,
        variant: "destructive",
      })
    } finally {
      setIsChatLoading(false)
    }
  }

  const handleSignOut = () => {
    api.logout()
    router.push("/")
  }

  const getSeverityBadgeVariant = (severity: string | null) => {
    switch (severity) {
      case "high": return "destructive"
      case "medium": return "warning"
      case "low": return "outline"
      default: return "default"
    }
  }

  const formatMetricType = (type: string) => {
    return type.replace(/_/g, " ").replace(/\b\w/g, l => l.toUpperCase())
  }

  const formatTimeAgo = (dateStr: string) => {
    const date = new Date(dateStr)
    const now = new Date()
    const diffMs = now.getTime() - date.getTime()
    const diffHours = Math.floor(diffMs / (1000 * 60 * 60))
    const diffDays = Math.floor(diffHours / 24)
    
    if (diffDays > 0) return `${diffDays}d ago`
    if (diffHours > 0) return `${diffHours}h ago`
    return "Recently"
  }

  // Generate summary text based on data
  const getSummaryText = () => {
    // For daily view, use the AI-generated daily summary
    if (viewMode === "daily") {
      if (dailySummary?.summary) return dailySummary.summary
      return "Loading your daily health summary..."
    }
    
    // For weekly view, use the insights or build from data
    if (insights) return insights
    
    if (viewMode === "weekly" && weeklySummary) {
      const parts = []
      if (weeklySummary.average_steps) parts.push(`${Math.round(weeklySummary.average_steps).toLocaleString()} steps/day`)
      if (weeklySummary.average_sleep_minutes) parts.push(`${Math.round(weeklySummary.average_sleep_minutes / 60 * 10) / 10} hours of sleep/night`)
      if (weeklySummary.average_calories) parts.push(`${Math.round(weeklySummary.average_calories).toLocaleString()} calories/day`)
      if (weeklySummary.average_heart_rate) parts.push(`average heart rate of ${Math.round(weeklySummary.average_heart_rate)} bpm`)
      
      return parts.length > 0
        ? `Over the past ${weeklySummary.days_with_data} days, you averaged ${parts.join(", ")}.`
        : "No data available for this week."
    }
    
    return "Loading your health insights..."
  }

  return (
    <div className="min-h-screen bg-gradient-to-br from-emerald-50 via-teal-50 to-cyan-50 dark:from-zinc-950 dark:via-zinc-900 dark:to-zinc-950">
      {/* Header */}
      <header className="border-b bg-white/50 dark:bg-zinc-900/50 backdrop-blur-sm sticky top-0 z-10">
        <div className="max-w-6xl mx-auto px-4 py-4 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-emerald-500 to-teal-600 flex items-center justify-center shadow-lg">
              <svg
                className="w-5 h-5 text-white"
                fill="none"
                stroke="currentColor"
                viewBox="0 0 24 24"
              >
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeWidth={2}
                  d="M4.318 6.318a4.5 4.5 0 000 6.364L12 20.364l7.682-7.682a4.5 4.5 0 00-6.364-6.364L12 7.636l-1.318-1.318a4.5 4.5 0 00-6.364 0z"
                />
              </svg>
            </div>
            <h1 className="text-xl font-bold">Health Insights</h1>
          </div>
          <div className="flex items-center gap-4">
            <Tabs value={viewMode} onValueChange={(v) => setViewMode(v as "daily" | "weekly")}>
              <TabsList>
                <TabsTrigger value="daily">Daily</TabsTrigger>
                <TabsTrigger value="weekly">Weekly</TabsTrigger>
              </TabsList>
            </Tabs>
            {viewMode === "daily" && (
              <Input
                type="date"
                value={selectedDate}
                onChange={handleDateChange}
                max={getMaxDate()}
                className="w-40"
              />
            )}
            <Button variant="outline" size="sm" onClick={handleSignOut}>
              Sign Out
            </Button>
          </div>
        </div>
      </header>

      <div className="max-w-6xl mx-auto px-4 py-8 space-y-8">
        {/* Hero Card - Summary */}
        <Card className="bg-gradient-to-br from-emerald-500 to-teal-600 text-white border-none overflow-hidden relative">
          <div className="absolute top-0 right-0 w-64 h-64 bg-white/10 rounded-full -mr-32 -mt-32" />
          <div className="absolute bottom-0 left-0 w-48 h-48 bg-white/10 rounded-full -ml-24 -mb-24" />
          <CardHeader className="relative z-10">
            <div className="flex items-center justify-between">
              <div>
                {isLoading ? (
                  <>
                    <Skeleton className="h-9 w-64 bg-white/20 mb-2" />
                    <Skeleton className="h-5 w-48 bg-white/20" />
                  </>
                ) : (
                  <>
                    <CardTitle className="text-3xl mb-2">
                      {getGreeting()}, {userName}!
                    </CardTitle>
                    <CardDescription className="text-emerald-50 text-base">
                      Your {viewMode === "daily" ? "daily" : "weekly"} health insights
                    </CardDescription>
                  </>
                )}
              </div>
              <div className="text-right">
                {isLoading ? (
                  <>
                    <Skeleton className="h-4 w-20 bg-white/20 mb-1 ml-auto" />
                    <Skeleton className="h-8 w-16 bg-white/20 ml-auto" />
                  </>
                ) : (
                  <>
                    <div className="text-sm text-emerald-50">
                      {viewMode === "daily" 
                        ? parseLocalDate(selectedDate).toLocaleDateString("en-US", { weekday: "long" })
                        : "Past 7 Days"
                      }
                    </div>
                    <div className="text-2xl font-bold">
                      {viewMode === "daily" 
                        ? parseLocalDate(selectedDate).toLocaleDateString("en-US", { month: "short", day: "numeric" })
                        : `${weeklySummary?.days_with_data || 0} days`
                      }
                    </div>
                  </>
                )}
              </div>
            </div>
          </CardHeader>
          <CardContent className="relative z-10">
            <div className="bg-white/20 backdrop-blur-sm rounded-xl p-6 mt-4">
              {isLoading ? (
                <div className="space-y-2">
                  <Skeleton className="h-4 w-full bg-white/20" />
                  <Skeleton className="h-4 w-full bg-white/20" />
                  <Skeleton className="h-4 w-3/4 bg-white/20" />
                </div>
              ) : (
                <div className="text-emerald-50 leading-relaxed text-base space-y-4">
                  {getSummaryText().split(/(?=\d+\.\s\*\*)/).filter(Boolean).map((section, index) => {
                    // Check if this looks like a numbered section with bold title
                    const match = section.match(/^(\d+)\.\s\*\*([^*]+)\*\*:?\s*(.*)$/s)
                    if (match) {
                      const [, num, title, content] = match
                      return (
                        <div key={index} className="border-l-2 border-white/30 pl-4">
                          <p className="font-semibold text-white mb-1">{num}. {title}</p>
                          <p className="text-emerald-100">{content.trim()}</p>
                        </div>
                      )
                    }
                    // Regular text without formatting
                    return <p key={index}>{section.trim()}</p>
                  })}
                </div>
              )}
            </div>
            
            {/* Quick Stats */}
            {!isLoading && (
              <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mt-6">
                {viewMode === "daily" && dailySummary?.metrics && (
                  <>
                    <div className="bg-white/10 rounded-lg p-4 text-center">
                      <div className="text-2xl font-bold">{dailySummary.metrics.steps?.toLocaleString() || "—"}</div>
                      <div className="text-sm text-emerald-100">Steps</div>
                    </div>
                    <div className="bg-white/10 rounded-lg p-4 text-center">
                      <div className="text-2xl font-bold">
                        {dailySummary.metrics.sleep_hours ? `${dailySummary.metrics.sleep_hours}h` : "—"}
                      </div>
                      <div className="text-sm text-emerald-100">Sleep</div>
                    </div>
                    <div className="bg-white/10 rounded-lg p-4 text-center">
                      <div className="text-2xl font-bold">{dailySummary.metrics.calories_burned?.toLocaleString() || "—"}</div>
                      <div className="text-sm text-emerald-100">Calories</div>
                    </div>
                    <div className="bg-white/10 rounded-lg p-4 text-center">
                      <div className="text-2xl font-bold">
                        {dailySummary.metrics.avg_heart_rate || "—"}
                      </div>
                      <div className="text-sm text-emerald-100">Avg HR</div>
                    </div>
                  </>
                )}
                {viewMode === "weekly" && weeklySummary && (
                  <>
                    <div className="bg-white/10 rounded-lg p-4 text-center">
                      <div className="text-2xl font-bold">
                        {weeklySummary.average_steps ? Math.round(weeklySummary.average_steps).toLocaleString() : "—"}
                      </div>
                      <div className="text-sm text-emerald-100">Avg Steps/Day</div>
                    </div>
                    <div className="bg-white/10 rounded-lg p-4 text-center">
                      <div className="text-2xl font-bold">
                        {weeklySummary.average_sleep_minutes ? `${Math.round(weeklySummary.average_sleep_minutes / 60 * 10) / 10}h` : "—"}
                      </div>
                      <div className="text-sm text-emerald-100">Avg Sleep</div>
                    </div>
                    <div className="bg-white/10 rounded-lg p-4 text-center">
                      <div className="text-2xl font-bold">
                        {weeklySummary.average_calories ? Math.round(weeklySummary.average_calories).toLocaleString() : "—"}
                      </div>
                      <div className="text-sm text-emerald-100">Avg Calories</div>
                    </div>
                    <div className="bg-white/10 rounded-lg p-4 text-center">
                      <div className="text-2xl font-bold">
                        {weeklySummary.average_heart_rate ? Math.round(weeklySummary.average_heart_rate) : "—"}
                      </div>
                      <div className="text-sm text-emerald-100">Avg HR</div>
                    </div>
                  </>
                )}
              </div>
            )}
          </CardContent>
        </Card>

        {/* Chat Feature - Center Focus */}
        <Card className="min-h-[500px] flex flex-col">
          <CardHeader className="border-b">
            <CardTitle className="flex items-center gap-2">
              <svg
                className="w-5 h-5 text-emerald-600"
                fill="none"
                stroke="currentColor"
                viewBox="0 0 24 24"
              >
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeWidth={2}
                  d="M8 10h.01M12 10h.01M16 10h.01M9 16H5a2 2 0 01-2-2V6a2 2 0 012-2h14a2 2 0 012 2v8a2 2 0 01-2 2h-5l-5 5v-5z"
                />
              </svg>
              Health Assistant
            </CardTitle>
            <CardDescription>
              Ask me anything about your health data and insights
            </CardDescription>
          </CardHeader>
          <CardContent className="flex-1 p-0 flex flex-col">
            <div className="flex-1 p-6 overflow-y-auto max-h-[400px]">
              <div className="space-y-4">
                {messages.map((message) => (
                  <div
                    key={message.id}
                    className={`flex ${message.sender === "user" ? "justify-end" : "justify-start"}`}
                  >
                    <div
                      className={`max-w-[80%] rounded-2xl px-4 py-3 ${
                        message.sender === "user"
                          ? "bg-gradient-to-r from-emerald-500 to-teal-600 text-white"
                          : "bg-zinc-100 dark:bg-zinc-800 text-foreground"
                      }`}
                    >
                      {message.sender === "user" ? (
                        <p className="text-sm">{message.text}</p>
                      ) : (
                        <div className="text-sm">{formatChatMessage(message.text)}</div>
                      )}
                      {message.sources && message.sources.length > 0 && (
                        <div className="mt-2 pt-2 border-t border-zinc-200 dark:border-zinc-700">
                          <p className="text-xs text-muted-foreground">
                            Sources: {message.sources.map((s, i) => s.type || s.date || `#${i + 1}`).join(", ")}
                          </p>
                        </div>
                      )}
                    </div>
                  </div>
                ))}
                {isChatLoading && (
                  <div className="flex justify-start">
                    <div className="bg-zinc-100 dark:bg-zinc-800 rounded-2xl px-4 py-3">
                      <div className="flex items-center gap-2">
                        <div className="w-2 h-2 bg-emerald-500 rounded-full animate-bounce" style={{ animationDelay: "0ms" }} />
                        <div className="w-2 h-2 bg-emerald-500 rounded-full animate-bounce" style={{ animationDelay: "150ms" }} />
                        <div className="w-2 h-2 bg-emerald-500 rounded-full animate-bounce" style={{ animationDelay: "300ms" }} />
                      </div>
                    </div>
                  </div>
                )}
                <div ref={messagesEndRef} />
              </div>
            </div>
            <div className="p-4 border-t">
              <form onSubmit={handleSendMessage} className="flex gap-2">
                <Input
                  placeholder="Ask about your health insights..."
                  value={inputMessage}
                  onChange={(e: React.ChangeEvent<HTMLInputElement>) => setInputMessage(e.target.value)}
                  disabled={isChatLoading}
                  className="flex-1"
                />
                <Button type="submit" disabled={isChatLoading || !inputMessage.trim()}>
                  <svg
                    className="w-4 h-4"
                    fill="none"
                    stroke="currentColor"
                    viewBox="0 0 24 24"
                  >
                    <path
                      strokeLinecap="round"
                      strokeLinejoin="round"
                      strokeWidth={2}
                      d="M12 19l9 2-9-18-9 18 9-2zm0 0v-8"
                    />
                  </svg>
                </Button>
              </form>
            </div>
          </CardContent>
        </Card>

        {/* Anomalies Section */}
        <div>
          <h2 className="text-2xl font-bold mb-4">Detected Anomalies</h2>
          {isLoading ? (
            <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
              {[1, 2, 3].map((i) => (
                <Card key={i}>
                  <CardHeader>
                    <div className="flex items-start justify-between mb-2">
                      <Skeleton className="h-5 w-20" />
                      <Skeleton className="h-4 w-16" />
                    </div>
                    <Skeleton className="h-6 w-40" />
                  </CardHeader>
                  <CardContent>
                    <Skeleton className="h-4 w-full" />
                    <Skeleton className="h-4 w-3/4 mt-2" />
                  </CardContent>
                </Card>
              ))}
            </div>
          ) : anomalies.length === 0 ? (
            <Card className="p-8 text-center">
              <div className="text-muted-foreground">
                <svg
                  className="w-12 h-12 mx-auto mb-4 opacity-50"
                  fill="none"
                  stroke="currentColor"
                  viewBox="0 0 24 24"
                >
                  <path
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    strokeWidth={2}
                    d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z"
                  />
                </svg>
                <p className="text-lg font-medium">No anomalies detected</p>
                <p className="text-sm">Your health metrics are looking normal!</p>
              </div>
            </Card>
          ) : (
            <>
              <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                {(showAllAnomalies ? anomalies : anomalies.slice(0, 6)).map((anomaly) => (
                  <Card key={anomaly.id} className="hover:shadow-xl transition-shadow">
                    <CardHeader>
                      <div className="flex items-start justify-between mb-2">
                        <Badge variant={getSeverityBadgeVariant(anomaly.severity)}>
                          {formatMetricType(anomaly.metric_type)}
                        </Badge>
                        <span className="text-xs text-muted-foreground">
                          {formatTimeAgo(anomaly.detected_at)}
                        </span>
                      </div>
                      <CardTitle className="text-lg">
                        {anomaly.anomaly_type 
                          ? formatMetricType(anomaly.anomaly_type)
                          : `${anomaly.severity || "Low"} Priority Alert`
                        }
                      </CardTitle>
                    </CardHeader>
                    <CardContent>
                      <p className="text-sm text-muted-foreground">
                        {anomaly.description || anomaly.ai_explanation || 
                          (anomaly.value != null 
                            ? `Value: ${anomaly.value.toFixed(1)} (expected: ${anomaly.expected_value?.toFixed(1) || "N/A"})`
                            : "Health metric anomaly detected"
                          )
                        }
                      </p>
                    </CardContent>
                  </Card>
                ))}
              </div>
              {anomalies.length > 6 && (
                <div className="mt-4 text-center">
                  <Button
                    variant="outline"
                    onClick={() => setShowAllAnomalies(!showAllAnomalies)}
                  >
                    {showAllAnomalies ? "Show Less" : `Show More (${anomalies.length - 6} more)`}
                  </Button>
                </div>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  )
}