import { useEffect } from 'react'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { AuthProvider, useAuth } from './auth/AuthContext'
import { LanguageProvider, useLanguage } from './i18n/LanguageContext'
import ProtectedRoute from './components/ProtectedRoute'
import { ToastProvider } from './components/ToastProvider'
import LoginPage from './pages/LoginPage'
import RegisterPage from './pages/RegisterPage'
import OnboardingPage from './pages/onboarding/OnboardingPage'
import JobListPage from './pages/JobListPage'
import JobDetailPage from './pages/JobDetailPage'
import CvDraftEditorPage from './pages/CvDraftEditorPage'
import CoverLetterDraftEditorPage from './pages/CoverLetterDraftEditorPage'
import SettingsPage from './pages/settings/SettingsPage'
import SearchesSection from './pages/searches/SearchesSection'
import LimitsPage from './pages/settings/LimitsPage'
import PrivacyPage from './pages/settings/PrivacyPage'
import WishPage from './pages/searches/WishPage'
import TextSizePage from './pages/settings/TextSizePage'
import ProfilePage from './pages/ProfilePage'
import ApplicationsPage from './pages/applications/ApplicationsPage'
import ApplicationPage from './pages/applications/ApplicationPage'
import AnswersPage from './pages/applications/AnswersPage'
import PortalAccountsPage from './pages/applications/PortalAccountsPage'
import LegalPage from './pages/LegalPage'
import VerifyEmailPage from './pages/VerifyEmailPage'
import ForgotPasswordPage from './pages/ForgotPasswordPage'
import ResetPasswordPage from './pages/ResetPasswordPage'
import ConfirmEmailChangePage from './pages/ConfirmEmailChangePage'
import NotFoundPage from './pages/NotFoundPage'
import AppShell from './components/AppShell'
import SystemBanner from './components/SystemBanner'
import NetworkErrorNotice from './components/NetworkErrorNotice'

// Una volta caricato l'account, la sua preferenza salvata (interface_language)
// prevale sul rilevamento da dispositivo usato come default iniziale.
function AccountLanguageSync() {
  const { user } = useAuth()
  const { lang, setLang } = useLanguage()

  useEffect(() => {
    if (user?.interface_language && user.interface_language !== lang) {
      setLang(user.interface_language)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user])

  return null
}

export default function App() {
  return (
    <LanguageProvider>
      <AuthProvider>
        <ToastProvider>
          <AccountLanguageSync />
          <NetworkErrorNotice />
          <BrowserRouter>
            <AppShell banner={<SystemBanner />}>
              <Routes>
                <Route path="/" element={<Navigate to="/list" replace />} />
                <Route path="/login" element={<LoginPage />} />
                <Route path="/register" element={<RegisterPage />} />
                <Route path="/privacy" element={<LegalPage document="privacy" />} />
                <Route path="/terms" element={<LegalPage document="terms" />} />
                <Route path="/verify-email" element={<VerifyEmailPage />} />
                <Route path="/forgot-password" element={<ForgotPasswordPage />} />
                <Route path="/reset-password" element={<ResetPasswordPage />} />
                <Route path="/confirm-email-change" element={<ConfirmEmailChangePage />} />
                <Route
                  path="/onboarding"
                  element={
                    <ProtectedRoute>
                      <OnboardingPage />
                    </ProtectedRoute>
                  }
                />
                {/* Home eliminata (Sprint 73, SPEC-DELTA A1): statistiche e raccolta sono in Jobs. */}
                <Route path="/home" element={<Navigate to="/list" replace />} />
                <Route
                  path="/list"
                  element={
                    <ProtectedRoute>
                      <JobListPage />
                    </ProtectedRoute>
                  }
                />
                <Route
                  path="/jobs/:id"
                  element={
                    <ProtectedRoute>
                      <JobDetailPage />
                    </ProtectedRoute>
                  }
                />
                <Route
                  path="/jobs/:id/cv-editor"
                  element={
                    <ProtectedRoute>
                      <CvDraftEditorPage />
                    </ProtectedRoute>
                  }
                />
                <Route
                  path="/jobs/:id/cover-letter-editor"
                  element={
                    <ProtectedRoute>
                      <CoverLetterDraftEditorPage />
                    </ProtectedRoute>
                  }
                />
                <Route
                  path="/settings"
                  element={
                    <ProtectedRoute>
                      <SettingsPage />
                    </ProtectedRoute>
                  }
                />
                {/* Sprint 87 (A21): sezione Ricerche; i vecchi indirizzi portano qui. */}
                <Route
                  path="/searches"
                  element={
                    <ProtectedRoute>
                      <SearchesSection />
                    </ProtectedRoute>
                  }
                />
                <Route
                  path="/searches/wish"
                  element={
                    <ProtectedRoute>
                      <WishPage />
                    </ProtectedRoute>
                  }
                />
                <Route path="/settings/searches" element={<Navigate to="/searches" replace />} />
                <Route path="/settings/wish" element={<Navigate to="/searches/wish" replace />} />
                <Route
                  path="/settings/limits"
                  element={
                    <ProtectedRoute>
                      <LimitsPage />
                    </ProtectedRoute>
                  }
                />
                <Route
                  path="/settings/privacy"
                  element={
                    <ProtectedRoute>
                      <PrivacyPage />
                    </ProtectedRoute>
                  }
                />
                <Route
                  path="/settings/text-size"
                  element={
                    <ProtectedRoute>
                      <TextSizePage />
                    </ProtectedRoute>
                  }
                />
                <Route path="/settings/*" element={<Navigate to="/settings" replace />} />
                {/* Sprint 90 (A29–A33): sezione Candidature (bloccata per Free e Pro). */}
                <Route
                  path="/applications"
                  element={
                    <ProtectedRoute>
                      <ApplicationsPage />
                    </ProtectedRoute>
                  }
                />
                <Route
                  path="/applications/answers"
                  element={
                    <ProtectedRoute>
                      <AnswersPage />
                    </ProtectedRoute>
                  }
                />
                {/* Sprint 95 (strada A): accessi ai portali salvati. */}
                <Route
                  path="/applications/accounts"
                  element={
                    <ProtectedRoute>
                      <PortalAccountsPage />
                    </ProtectedRoute>
                  }
                />
                <Route
                  path="/applications/:jobId"
                  element={
                    <ProtectedRoute>
                      <ApplicationPage />
                    </ProtectedRoute>
                  }
                />
                <Route
                  path="/profile"
                  element={
                    <ProtectedRoute>
                      <ProfilePage />
                    </ProtectedRoute>
                  }
                />
                <Route path="*" element={<NotFoundPage />} />
              </Routes>
            </AppShell>
          </BrowserRouter>
        </ToastProvider>
      </AuthProvider>
    </LanguageProvider>
  )
}
