import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Route, Routes } from 'react-router-dom'
import { Toaster } from 'sonner'
import { AppShell } from '@/components/app-shell'
import { DashboardPage } from '@/pages/dashboard-page'
import { InvestigationPage } from '@/pages/investigation-page'
import { EmptyState } from '@/components/common'
import './index.css'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <BrowserRouter>
      <Routes>
        <Route element={<AppShell />}>
          <Route index element={<DashboardPage />} />
          <Route path="investigations/:id" element={<InvestigationPage />} />
          <Route path="*" element={<EmptyState title="Page not found" description="Head back to the dashboard." />} />
        </Route>
      </Routes>
    </BrowserRouter>
    <Toaster position="bottom-right" richColors closeButton />
  </StrictMode>,
)
