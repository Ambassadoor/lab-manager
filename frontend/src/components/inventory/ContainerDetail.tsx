import {
  Box,
  Card,
  CardContent,
  CardHeader,
  Chip,
  Divider,
  IconButton,
  ListItemIcon,
  ListItemText,
  Menu,
  MenuItem,
  Skeleton,
  Stack,
  Tooltip,
  Typography,
} from '@mui/material';
import { useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { getContainerDetails } from '../../api/inventory';
import { containerKeys, printerKeys, dashboardKeys } from '../../api/queryKeys';
import { type ContainerListItem, type Dashboard } from '../../types';
import {
  Close,
  DeleteOutlined,
  Edit,
  EditNote,
  MoreVert,
  Print,
  RestoreFromTrash,
  UnfoldMore,
  UploadFile,
} from '@mui/icons-material';
import { QueryClient, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { WeighInTable } from './WeighinTable';
import { NotFound } from '../shared/NotFound';
import { useAuth } from '../../context/AuthContext';
import { hasRoleAtLeast } from '../shared/roles';
import { SdsUploadDialog } from '../sds/SdsUploadDialog';
import { SdsCorrectDialog } from '../sds/SdsCorrectDialog';
import { PendingResultSnackbar } from '../shared/PendingResultSnackbar';
import { PrintResultSnackbar } from '../shared/PrintResultSnackbar';
import { printContainerLabel } from '../shared/printTemplates';
import { ContainerView } from './ContainerView';
import { ContainerEditForm } from './ContainerEditForm';
import { DiscardDialog } from './DiscardDialog';
import { ChemicalView } from './chemicals/ChemicalView';

type ContainerDetailProps = {
  data?: ContainerListItem;
  onClose?: () => void;
  // Overrides the card's default look (outlined when given `data`, as in the
  // Containers drawer) — e.g. to match elevated sibling panels on Locations.
  elevation?: number;
};

// Container detail card: the routed full page (/inventory/containers/:id),
// or — given `data` — the Containers drawer / Locations preview. Owns the
// data, header and actions menu; the body is ContainerView or, while
// editing, ContainerEditForm.

const findInLists = (queryClient: QueryClient, slug: string) => {
  for (const [k, rows] of queryClient.getQueriesData<ContainerListItem[]>({
    queryKey: containerKeys.list(),
  })) {
    const row = rows?.find((c) => c.slug === slug);
    if (row) {
      return { row, updatedAt: queryClient.getQueryState(k)?.dataUpdatedAt };
    }
  }
  for (const [k, rows] of queryClient.getQueriesData<Dashboard>({
    queryKey: dashboardKeys.all,
  })) {
    if (!rows) continue;
    for (const items of Object.values(rows)) {
      const row = items.find((c) => c.slug === slug);
      if (row) {
        return { row, updatedAt: queryClient.getQueryState(k)?.dataUpdatedAt };
      }
    }
  }
};

export const ContainerDetail = ({ data, onClose, elevation }: ContainerDetailProps) => {
  const { user } = useAuth();
  const canEdit = hasRoleAtLeast(user, 'stockroom');
  const canDiscard = hasRoleAtLeast(user, 'coordinator');

  const navigate = useNavigate();
  const [editing, setEditing] = useState(false);
  const [sdsDialogOpen, setSdsDialogOpen] = useState(false);
  const [discardOpen, setDiscardOpen] = useState(false);
  // Correcting the latest SDS: fix the document, or (wrong document) replace it
  const [correctOpen, setCorrectOpen] = useState(false);
  const [replaceOpen, setReplaceOpen] = useState(false);
  const [menuAnchor, setMenuAnchor] = useState<HTMLElement | null>(null);
  // Close the menu before running the action, same as Locations.tsx's row menu
  const menuAction = (fn: () => void) => () => {
    setMenuAnchor(null);
    fn();
  };
  const params = useParams();

  const seed: ContainerListItem | undefined = data ?? undefined;

  const queryClient = useQueryClient();
  const slug = params.id ?? seed?.slug;
  const summary = slug ? findInLists(queryClient, slug) : undefined;

  const {
    data: container,
    isPending,
    isError,
  } = useQuery({
    queryKey: containerKeys.detail(slug!),
    queryFn: () => getContainerDetails(slug!),
    enabled: !!slug,
  });

  const printMutation = useMutation({
    mutationFn: printContainerLabel,
    // The one place here the printer's own hardware state (media, errors)
    // is guaranteed to have just changed — refetch the nav bar's status
    // indicator instead of waiting on its own poll interval.
    onSettled: () => queryClient.invalidateQueries({ queryKey: printerKeys.status() }),
  });

  // A 404 (bad :id in the URL) lands in this query's own error state —
  // TanStack Query doesn't propagate query errors to the router's
  // ErrorBoundary on its own (no throwOnError configured) — so it has to be
  // checked here rather than relying on App.tsx's error page.
  if (isError) return <NotFound />;

  const checkedOut = container?.checkout_status?.action === 'out';
  const discarded = !!container?.date_discarded;

  return (
    <>
      {/* Only the routed (:id) view, not the Containers.tsx drawer — an
          already-open drawer for an unrelated container shouldn't show a
          toast meant for whichever container ContainerForm just created.
          See pendingActionResult.ts for why this can't just be a normal
          local Snackbar here. */}
      {!onClose && <PendingResultSnackbar />}
      <PrintResultSnackbar mutation={printMutation} label="Container label" />
      {canEdit && !isPending && (
        <SdsUploadDialog
          open={sdsDialogOpen}
          setOpen={setSdsDialogOpen}
          containerId={container.id}
          chemicalId={container.chemical?.id}
          manufacturer={container.manufacturer}
          productNum={container.product_num}
        />
      )}
      {canEdit && !isPending && container.latest_sds && (
        <>
          <SdsCorrectDialog
            sds={container.latest_sds}
            open={correctOpen}
            onClose={() => setCorrectOpen(false)}
            onWrongDocument={() => setReplaceOpen(true)}
          />
          <SdsUploadDialog
            open={replaceOpen}
            setOpen={setReplaceOpen}
            containerId={container.id}
            chemicalId={container.chemical?.id}
            manufacturer={container.manufacturer}
            productNum={container.product_num}
            replacing={container.latest_sds}
          />
        </>
      )}
      {canDiscard && !isPending && (
        <DiscardDialog
          container={container}
          open={discardOpen}
          onClose={() => setDiscardOpen(false)}
        />
      )}
      <Box sx={{ display: 'flex', justifyContent: 'center' }}>
        <Card
          sx={{
            // Full width on a phone; in the drawer or preview (`data`), at
            // least wide enough for the detail rows' values to fit
            width: { xs: '100%', md: data ? '25dvw' : '50dvw' },
            minWidth: { sm: data ? 340 : undefined },
            alignSelf: 'center',
          }}
          variant={data && elevation === undefined ? 'outlined' : 'elevation'}
          elevation={elevation ?? (data ? 0 : 4)}
        >
          {/* Header stays the same in view and edit mode (the Name field
              lives in the edit form) so the card doesn't jump on toggle */}
          <CardHeader
            title={isPending ? summary ? summary.row.name : <Skeleton /> : container.name}
            subheader={
              <Stack
                direction="row"
                spacing={1}
                sx={{ alignItems: 'center', flexWrap: 'wrap', mt: 0.5 }}
              >
                <span>
                  {isPending ? summary ? summary.row.label : <Skeleton /> : container.label}
                </span>
                {isPending ? (
                  <Skeleton
                    variant="rounded"
                    width={72}
                    height={32}
                    sx={{ borderRadius: '16px' }}
                  />
                ) : discarded ? (
                  <Chip size="small" label="Discarded" />
                ) : (
                  <Chip
                    size="small"
                    color={checkedOut ? 'warning' : 'success'}
                    label={
                      checkedOut
                        ? `Checked out by ${container.checkout_status?.holder_display}`
                        : 'Available'
                    }
                  />
                )}
              </Stack>
            }
            action={
              !isPending && (
                <Box>
                  {(data || canEdit || canDiscard) && (
                    <Tooltip title="Actions">
                      <IconButton
                        aria-haspopup="menu"
                        onClick={(e) => setMenuAnchor(e.currentTarget)}
                      >
                        <MoreVert />
                      </IconButton>
                    </Tooltip>
                  )}
                  <Menu
                    anchorEl={menuAnchor}
                    open={menuAnchor !== null}
                    onClose={() => setMenuAnchor(null)}
                    anchorOrigin={{ vertical: 'bottom', horizontal: 'right' }}
                    transformOrigin={{ vertical: 'top', horizontal: 'right' }}
                  >
                    {data && (
                      <MenuItem
                        // Absolute — this panel is also embedded on the
                        // Inventory page, where a relative path breaks
                        onClick={menuAction(() =>
                          navigate(`/inventory/containers/${data.slug}`, { state: data })
                        )}
                      >
                        <ListItemIcon>
                          <UnfoldMore fontSize="small" />
                        </ListItemIcon>
                        <ListItemText>Open full page</ListItemText>
                      </MenuItem>
                    )}
                    {/* Hidden while editing — the form's own Cancel covers leaving */}
                    {canEdit && !editing && (
                      <MenuItem onClick={menuAction(() => setEditing(true))}>
                        <ListItemIcon>
                          <Edit fontSize="small" color="info" />
                        </ListItemIcon>
                        <ListItemText>Edit</ListItemText>
                      </MenuItem>
                    )}
                    {canEdit && (
                      <MenuItem onClick={menuAction(() => printMutation.mutate(container))}>
                        <ListItemIcon>
                          <Print fontSize="small" color="success" />
                        </ListItemIcon>
                        <ListItemText>Print label</ListItemText>
                      </MenuItem>
                    )}
                    {canEdit && (
                      <MenuItem onClick={menuAction(() => setSdsDialogOpen(true))}>
                        <ListItemIcon>
                          <UploadFile fontSize="small" />
                        </ListItemIcon>
                        <ListItemText>
                          {container.latest_sds ? 'Upload new SDS revision' : 'Upload SDS'}
                        </ListItemText>
                      </MenuItem>
                    )}
                    {canEdit && container.latest_sds && (
                      <MenuItem onClick={menuAction(() => setCorrectOpen(true))}>
                        <ListItemIcon>
                          <EditNote fontSize="small" />
                        </ListItemIcon>
                        <ListItemText>Correct SDS</ListItemText>
                      </MenuItem>
                    )}
                    {canDiscard && (
                      <MenuItem onClick={menuAction(() => setDiscardOpen(true))}>
                        <ListItemIcon>
                          {discarded ? (
                            <RestoreFromTrash fontSize="small" />
                          ) : (
                            <DeleteOutlined fontSize="small" color="error" />
                          )}
                        </ListItemIcon>
                        <ListItemText>{discarded ? 'Restore' : 'Mark as discarded'}</ListItemText>
                      </MenuItem>
                    )}
                  </Menu>
                  {onClose && (
                    <Tooltip title="Close">
                      <IconButton onClick={onClose}>
                        <Close />
                      </IconButton>
                    </Tooltip>
                  )}
                </Box>
              )
            }
          />
          <Divider />
          {!isPending && editing ? (
            <ContainerEditForm container={container} onDone={() => setEditing(false)} />
          ) : (
            <CardContent sx={{ pb: 0 }}>
              <Typography variant="subtitle2" color="text.secondary" gutterBottom>
                Product Details
              </Typography>
              {container ? (
                <ContainerView container={container} showCurrentWeight={!!data} />
              ) : summary ? (
                <ContainerView container={summary.row} showCurrentWeight={!!data} />
              ) : null}
            </CardContent>
          )}
          {/* Full page only — always shown rather than behind an expander,
              since the page has the room for it */}
          {!data && !editing && !isPending && (
            <>
              <Divider />
              <CardContent sx={{ pb: 0 }}>
                <Typography variant="subtitle2" color="text.secondary" gutterBottom>
                  Chemical Details
                </Typography>
                <ChemicalView chemical={container.chemical} />
              </CardContent>
              <Divider />
              <CardContent>
                <Typography variant="subtitle2" color="text.secondary" gutterBottom>
                  Weigh-in history
                </Typography>
                <WeighInTable slug={container.slug} />
              </CardContent>
            </>
          )}
        </Card>
      </Box>
    </>
  );
};
