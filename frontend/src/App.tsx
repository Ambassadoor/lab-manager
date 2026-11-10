import {
  Outlet,
  createBrowserRouter,
  RouterProvider,
  type RouteObject,
  useRouteError,
  isRouteErrorResponse,
  Navigate,
  useLocation,
} from 'react-router-dom';
import './App.css';
import { Error as ErrorIcon } from '@mui/icons-material';
import { Navbar } from './components/nav/Navbar';
import { useAuth } from './context/AuthContext';
import { Login } from './components/accounts/Login';
import { Register } from './components/accounts/Register';
import { Profile } from './components/accounts/Profile';
import { Users } from './components/accounts/Users';
import { UserDetail } from './components/accounts/UserDetail';
import { LabelTemplates } from './components/labels/LabelTemplates';
import { hasRoleAtLeast } from './components/shared/roles';
import type { Role } from './types';
import { Inventory } from './components/inventory/Inventory';
import { ContainerForm } from './components/inventory/ContainerForm';
import { ContainerDetail } from './components/inventory/ContainerDetail';
import { ContainerActions } from './components/inventory/ContainerActions';
import { Chemicals } from './components/inventory/chemicals/Chemicals';
import { ChemicalDetail } from './components/inventory/chemicals/ChemicalDetail';
import { Dashboard } from './components/inventory/Dashboard';
import { ScannerProvider } from './scanner/ScannerProvider';
import { NotFound, StatusPage } from './components/shared/NotFound';
import { SdsSearch } from './components/sds/SdsSearch';
import { SdsViewer } from './components/sds/SdsViewer';
import { useFeedback } from './components/feedback/FeedbackContext';
import { chipClasses } from '@mui/material';
import { Reports } from './components/reports/Reports';

// Component to show when an error is thrown. In practice this only ever
// sees plain unexpected exceptions today — this app has no React Router
// loaders/actions, and apiFetch's errors are caught locally by each query
// (see client.ts / ContainerDetail.tsx / ChemicalDetail.tsx for the 404
// case specifically), so they never reach here. The isRouteErrorResponse
// branch is kept for if a loader/action is ever added later — that's the
// only way a real route error response reaches this boundary.
function ErrorBoundary() {
  const error = useRouteError();
  const { openBugReport } = useFeedback();
  // Rendered inside Navbar's <Outlet />, so FeedbackProvider (main.tsx) and
  // the Help menu are both still mounted — the report opens over this page.
  const reportCrash = () => openBugReport({ crash: error });

  if (isRouteErrorResponse(error)) {
    return (
      <StatusPage
        icon={<ErrorIcon color="error" sx={{ fontSize: 64 }} />}
        title={`${error.status} ${error.statusText}`}
        message={error.data?.message || 'Something went wrong.'}
        onRetry={() => window.location.reload()}
        onReport={reportCrash}
      />
    );
  }

  // Not a route error response at all — an actual unexpected exception
  // during render. This is the one case a plain reload can plausibly fix
  // (a stale chunk after a deploy, a transient render bug); showing the 404
  // page here would say "page doesn't exist" about a real crash.
  return (
    <StatusPage
      icon={<ErrorIcon color="error" sx={{ fontSize: 64 }} />}
      title="Something went wrong"
      message={error instanceof Error ? error.message : 'An unexpected error occurred.'}
      onRetry={() => window.location.reload()}
      onReport={reportCrash}
    />
  );
}

export function RequireAuth() {
  const { user, loading } = useAuth();
  if (loading) return null;
  if (!user) return <Navigate to="/" replace />;
  return <Outlet />;
}

// Same shape as RequireAuth, plus a role floor — used for pages the backend
// itself restricts by role (see role_at_least in apps/users/permissions.py),
// so someone who can't use the page never lands on it in the first place
// rather than seeing it 403 after the fact.
export function RequireRole({ role }: { role: Role }) {
  const { user, loading } = useAuth();
  if (loading) return null;
  if (!user || !hasRoleAtLeast(user, role)) return <Navigate to="/" replace />;
  return <Outlet />;
}

// The Containers and Locations pages became one Inventory page. Old links
// and bookmarks keep their ?view= or ?location= on the way there.
function ToInventory() {
  const { search } = useLocation();
  return <Navigate to={{ pathname: '/inventory', search }} replace />;
}

export default function App() {
  const { user, loading } = useAuth();

  const routes: RouteObject[] = [
    {
      path: '/',
      // Inside the router, so a scan can navigate; around everything, so a
      // scan works on any page.
      element: (
        <ScannerProvider>
          <Navbar />
        </ScannerProvider>
      ),
      children: [
        {
          errorElement: <ErrorBoundary />,
          children: [
            { index: true, element: user ? <Dashboard /> : <Login /> },
            { path: 'login', element: <Login /> },
            { path: 'register', element: <Register /> },
            // Fully public — no RequireAuth — SDS viewing is public safety
            // information, matching the roles roadmap's "public SDS
            // viewing" decision. Reachable via Navbar's always-visible
            // "Search SDS" link.
            {
              path: 'sds',
              children: [
                { index: true, element: <SdsSearch /> },
                { path: ':id', element: <SdsViewer /> },
              ],
            },
            // Auth protected routes
            ...[
              {
                path: 'profile',
                element: <RequireAuth />,
                children: [{ index: true, element: <Profile /> }],
              },
              {
                path: 'users',
                element: <RequireRole role="lab_manager" />,
                children: [
                  { index: true, element: <Users /> },
                  { path: ':id', element: <UserDetail /> },
                ],
              },
              {
                path: 'label-templates',
                element: <RequireRole role="lab_manager" />,
                children: [{ index: true, element: <LabelTemplates /> }],
              },
              {
                path: 'inventory',
                element: <RequireAuth />,
                children: [
                  { index: true, element: <Inventory /> },
                  {
                    path: 'containers',
                    element: <Outlet />,
                    children: [
                      // The old Containers page, merged into Inventory
                      { index: true, element: <ToInventory /> },
                      {
                        path: 'new',
                        element: <RequireRole role="stockroom" />,
                        children: [{ index: true, element: <ContainerForm /> }],
                      },
                      { path: ':id', element: <ContainerDetail /> },
                      {
                        path: 'actions',
                        element: <RequireRole role="stockroom" />,
                        children: [{ index: true, element: <ContainerActions /> }],
                      },
                    ],
                  },
                  // The old Locations page, merged into Inventory
                  { path: 'locations', element: <ToInventory /> },
                  {
                    path: 'chemicals',
                    element: <Outlet />,
                    children: [
                      { index: true, element: <Chemicals /> },
                      { path: ':chemId', element: <ChemicalDetail /> },
                    ],
                  },
                ],
              },
              {
                path: 'reports',
                element: <RequireRole role='stockroom' />,
                children: [
                  { index: true, element: <Reports/>}
                ]
              }
            ],
            // Catches unsupported routes
            { path: '*', element: <NotFound /> },
          ],
        },
      ],
    },
  ];

  const router = createBrowserRouter(routes);

  // Only load page after auth has resolved
  if (loading) return null;

  return <RouterProvider router={router} />;
}
