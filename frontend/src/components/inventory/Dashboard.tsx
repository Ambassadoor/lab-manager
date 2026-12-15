import { HourglassDisabled, Inventory2, Logout, WarningAmber } from '@mui/icons-material';
import {
  Alert,
  Avatar,
  Button,
  Card,
  CardContent,
  CardHeader,
  Chip,
  Container,
  List,
  ListItem,
  ListItemButton,
  ListItemText,
  Skeleton,
  Stack,
} from '@mui/material';
import { useQuery } from '@tanstack/react-query';
import dayjs from 'dayjs';
import { useNavigate } from 'react-router-dom';
import { getDashboard } from '../../api/inventory';
import { dashboardKeys } from '../../api/queryKeys';
import type { DashboardContainers as ContainerType } from '../../types';
import type { ContainersViewKey } from './Inventory';

const EmptyState = ({ label }: { label: string }) => (
  <ListItem>
    <ListItemText
      primary={label}
      slotProps={{ primary: { color: 'text.secondary', sx: { fontStyle: 'italic' } } }}
    />
  </ListItem>
);

type DashboardSectionProps = {
  title: string;
  icon: React.ReactNode;
  color: 'primary' | 'warning' | 'info' | 'error';
  items: ContainerType;
  emptyLabel: string;
  secondary: (c: ContainerType[number]) => string;
  loading: boolean;
  viewKey: ContainersViewKey;
};

const DashboardSection = ({
  title,
  icon,
  color,
  items,
  emptyLabel,
  secondary,
  loading,
  viewKey,
}: DashboardSectionProps) => {
  const navigate = useNavigate();

  return (
    <Card
      elevation={2}
      sx={{ flex: '1 1 300px', minWidth: 280, display: 'flex', flexDirection: 'column' }}
    >
      <CardHeader
        avatar={<Avatar sx={{ bgcolor: `${color}.main` }}>{icon}</Avatar>}
        title={title}
        action={
          loading ? (
            <Skeleton variant="rounded" width={28} height={24} sx={{ mt: 1, mr: 1 }} />
          ) : (
            <Chip label={items.length} color={color} size="small" sx={{ mt: 1, mr: 1 }} />
          )
        }
      />
      <CardContent sx={{ flexGrow: 1, display: 'flex', flexDirection: 'column' }}>
        <List disablePadding sx={{ flexGrow: 1 }}>
          {loading ? (
            Array.from({ length: 3 }).map((_, i) => (
              <ListItem key={i} disableGutters>
                <ListItemText
                  primary={<Skeleton width="60%" />}
                  secondary={<Skeleton width="40%" />}
                />
              </ListItem>
            ))
          ) : items.length > 0 ? (
            items.slice(0, 5).map((c) => (
              <ListItemButton
                key={c.label}
                disableGutters
                onClick={() => navigate(`/inventory/containers/${c.slug}`)}
              >
                <ListItemText primary={c.name} secondary={secondary(c)} />
              </ListItemButton>
            ))
          ) : (
            <EmptyState label={emptyLabel} />
          )}
        </List>
        {!loading && items.length > 5 && (
          <Button
            size="small"
            sx={{ alignSelf: 'flex-end', mt: 1 }}
            onClick={() => navigate(`/inventory/?view=${viewKey}`)}
          >
            View More
          </Button>
        )}
      </CardContent>
    </Card>
  );
};

export const Dashboard = () => {
  const {
    data: { recently_added = [], restock_soon = [], checked_out = [], expiring_soon = [] } = {},
    isLoading,
    isError,
    error,
  } = useQuery({
    queryKey: dashboardKeys.all,
    queryFn: getDashboard,
    // Always refetch on view — this is an at-a-glance screen, and the global
    // 5-minute staleTime would otherwise let it show stale counts.
    staleTime: 0,
  });

  return (
    <Container sx={{ py: 2 }}>
      {isError && (
        <Alert severity="error" sx={{ mb: 2 }}>
          {error instanceof Error ? error.message : 'Failed to load dashboard data.'}
        </Alert>
      )}
      <Stack direction={'row'} useFlexGap spacing={2} sx={{ flexWrap: 'wrap' }}>
        <DashboardSection
          title="Recently Added"
          icon={<Inventory2 />}
          color="primary"
          items={recently_added}
          emptyLabel="No recently added containers"
          loading={isLoading}
          viewKey="recently_added"
          secondary={(c) =>
            `${c.label}${c.date_received ? ` · ${dayjs(c.date_received).format('MMM D, YYYY')}` : ''}`
          }
        />
        <DashboardSection
          title="Restock Soon"
          icon={<WarningAmber />}
          color="warning"
          items={restock_soon}
          emptyLabel="Nothing running low"
          loading={isLoading}
          viewKey="restock_soon"
          secondary={(c) => `${c.label} · ${c.percent_remaining}% remaining`}
        />
        <DashboardSection
          title="Checked Out"
          icon={<Logout />}
          color="info"
          items={checked_out}
          emptyLabel="Nothing checked out"
          loading={isLoading}
          viewKey="checked_out"
          secondary={(c) =>
            `${c.label}${c.checkout_status ? ` · by ${c.checkout_status.holder_display}` : ''}`
          }
        />
        <DashboardSection
          title="Expired/Expiring Soon"
          icon={<HourglassDisabled />}
          color="error"
          items={expiring_soon}
          emptyLabel="Nothing Expired or Expiring Soon"
          loading={isLoading}
          viewKey="expiring_soon"
          secondary={(c) =>
            `${c.label}${c.expiration_date ? ` · ${dayjs(c.expiration_date).format('MMM D, YYYY')}` : ''}`
          }
        />
      </Stack>
    </Container>
  );
};
