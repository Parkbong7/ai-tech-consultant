import { BrowserRouter, Route, Routes } from "react-router-dom";

import { SidebarLayout } from "./components";
import { DashboardPage } from "./pages/DashboardPage";
import { EvaluationsPage } from "./pages/EvaluationsPage";
import { FollowUpPage } from "./pages/FollowUpPage";
import { InboxPage } from "./pages/InboxPage";
import { KnowledgePage } from "./pages/KnowledgePage";
import { ScopePage } from "./pages/ScopePage";

export function App() {
  return (
    <BrowserRouter>
      <SidebarLayout>
        <Routes>
          <Route path="/" element={<DashboardPage />} />
          <Route path="/knowledge" element={<KnowledgePage />} />
          <Route path="/inbox" element={<InboxPage />} />
          <Route path="/scope" element={<ScopePage />} />
          <Route path="/follow-up" element={<FollowUpPage />} />
          <Route path="/evaluations" element={<EvaluationsPage />} />
        </Routes>
      </SidebarLayout>
    </BrowserRouter>
  );
}
