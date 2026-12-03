import { Alert, Box, IconButton, Typography, useTheme } from '@mui/material';
import { OpenInNew } from '@mui/icons-material';
import { getOverlayAlpha } from '@mui/material/styles';
import {
  createPart,
  inputStyleBordered,
  themeMaterial,
  type CellDoubleClickedEvent,
  type CellValueChangedEvent,
  type ColDef,
  type DisplayedColumnsChangedEvent,
  type FirstDataRenderedEvent,
  type GridSizeChangedEvent,
  type GetRowIdParams,
  type GridApi,
  type ICellRendererParams,
  type RowClickedEvent,
  type RowSelectionOptions,
} from 'ag-grid-community';
import { AgGridReact } from 'ag-grid-react';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useIsPhone } from './useIsPhone';

const NoRowsOverlay = () => <Typography color="text.secondary">No rows to display</Typography>;

type ErrorOverlayProps = { errorMessage?: string };

const ErrorOverlay = ({ errorMessage }: ErrorOverlayProps) => (
  <Alert severity="error" sx={{ justifyContent: 'center' }}>
    {errorMessage ?? 'There was an error loading the table.'}
  </Alert>
);

type OpenRowButtonProps<TData> = ICellRendererParams<TData> & {
  onOpen: (data: TData, event: React.MouseEvent) => void;
};

const OpenRowButton = <TData,>({ data, onOpen }: OpenRowButtonProps<TData>) =>
  data ? (
    <IconButton size="small" aria-label="Open details" onClick={(e) => onOpen(data, e)}>
      <OpenInNew fontSize="small" />
    </IconButton>
  ) : null;

const OPEN_COLUMN_ID = '__open';

// Sums the visible columns' widths, so the wrapper can shrink to match.
const visibleColumnsWidth = <TData,>(api: GridApi<TData>) =>
  api.getColumnState().reduce((sum, col) => sum + (col.hide ? 0 : (col.width ?? 0)), 0);

// themeMaterial's own styleMaterial part hardcodes the editing cell's
// height to `row-height + spacing * 3` and its padding to `spacing`, in raw
// CSS with !important — not themeable tokens, so no combination of
// inputHeight/cellEditingBorder/etc. params can override them. Overriding
// the CSS directly here, composed as part of the same theme object,
// guarantees correct injection order versus a separate global stylesheet
// (which could load/apply before or after ag-grid's own dynamically
// injected theme CSS).
const compactCellEditing = createPart({
  feature: 'compactCellEditing',
  css: '.ag-cell.ag-cell-inline-editing { height: var(--ag-row-height) !important; padding: 0 !important; }',
});

export type DataTableProps<TData> = {
  rowData: TData[] | undefined;
  columnDefs: ColDef<TData>[];
  getRowId?: (params: GetRowIdParams<TData>) => string;
  rowSelection?: RowSelectionOptions;
  isLoading?: boolean;
  isError?: boolean;
  errorMessage?: string;
  onRowClicked?: (e: RowClickedEvent<TData>) => void;
  onCellDoubleClicked?: (e: CellDoubleClickedEvent<TData>) => void;
  onCellValueChanged?: (e: CellValueChangedEvent<TData>) => void;
  // Opens a row: a double-click, or on a phone the button in a column pinned
  // to the right (a tapped row would also open when a tap only meant to stop
  // a scroll, and a double tap zooms the page there).
  // `event` is the click or double-click that opened it, when there is one
  // (e.g. to grow a dialog from where the user clicked).
  onRowOpen?: (data: TData, event?: React.MouseEvent | MouseEvent) => void;
  // The columns (field or colId) to keep on a phone; the rest are hidden,
  // and the kept ones stretch to the screen's width. All are shown if unset.
  phoneColumns?: string[];
  // Lets a single click start editing an editable cell instead of just
  // selecting it (ag-grid's default). Has no effect on non-editable cells.
  singleClickEdit?: boolean;
  height?: string | number;
  pageSize?: number;
  pageSizeOptions?: number[];
  // Matches MUI Paper's elevation scale (0-24) — this component imitates a
  // Paper's shadow + elevation-shaded background rather than wrapping an
  // actual <Paper>, since the grid's own internal surfaces (rows, menus,
  // cell editor inputs) need that same color directly, not just the outer
  // wrapper.
  elevation?: number;
  // Where the grid sits when its columns are narrower than the space it's
  // given (it shrinks to its content width — see onFirstDataRendered).
  // 'start' keeps it next to a sibling panel instead of floating in the middle.
  align?: 'center' | 'start';
  // Stretch columns to fill the full available width instead of shrinking
  // the grid to its content — for small tables embedded in a wider card.
  fillWidth?: boolean;
  // Drop the shadow but keep `elevation`'s background shade — for a table
  // sitting flush inside a Paper/Card of that same elevation.
  flat?: boolean;
};

export function DataTable<TData>({
  rowData,
  columnDefs,
  getRowId,
  rowSelection,
  isLoading,
  isError,
  errorMessage,
  onRowClicked,
  onCellDoubleClicked,
  onCellValueChanged,
  onRowOpen,
  phoneColumns,
  singleClickEdit,
  height = '80dvh',
  pageSize = 25,
  pageSizeOptions = [10, 25, 50],
  elevation = 4,
  align = 'center',
  fillWidth = false,
  flat = false,
}: DataTableProps<TData>) {
  const theme = useTheme();
  const [contentWidth, setContentWidth] = useState<number>();
  const isPhone = useIsPhone();
  const phoneLayout = isPhone && !!phoneColumns;
  const showOpenColumn = isPhone && !!onRowOpen;
  const stretchColumns = fillWidth || phoneLayout;
  const gridRef = useRef<AgGridReact<TData>>(null);

  // Read through a ref so the open column's defs don't change every time a
  // page passes a new inline onRowOpen.
  const onRowOpenRef = useRef(onRowOpen);
  useEffect(() => {
    onRowOpenRef.current = onRowOpen;
  }, [onRowOpen]);
  const openRow = useCallback(
    (data: TData, event: React.MouseEvent) => onRowOpenRef.current?.(data, event),
    []
  );

  const shownColumns = useMemo(() => {
    // `hide` is set on every column in both layouts: ag-grid keeps a column's
    // old state for any attribute a new def leaves out, so columns hidden
    // for a phone would otherwise stay hidden after widening the window.
    const columns: ColDef<TData>[] = columnDefs.map((col) => ({
      ...col,
      hide: phoneLayout
        ? col.hide || !phoneColumns.includes(col.colId ?? col.field ?? '')
        : (col.hide ?? false),
    }));
    if (showOpenColumn) {
      columns.push({
        colId: OPEN_COLUMN_ID,
        headerName: '',
        pinned: 'right',
        width: 48,
        suppressSizeToFit: true,
        suppressAutoSize: true,
        sortable: false,
        resizable: false,
        suppressMovable: true,
        suppressHeaderMenuButton: true,
        cellStyle: { padding: 0, display: 'flex', alignItems: 'center', justifyContent: 'center' },
        cellRenderer: OpenRowButton,
        cellRendererParams: { onOpen: openRow },
      });
    }
    return columns;
  }, [phoneLayout, phoneColumns, columnDefs, showOpenColumn, openRow]);

  // autoSizeStrategy only applies when the grid is created, so moving to a
  // layout that sizes columns to their content re-sizes them (and
  // re-measures the wrapper) here. ag-grid-react applies the new columnDefs
  // in its own effect, which runs before this parent one. Stretched columns
  // are fitted by fitStretchedColumns below instead.
  useEffect(() => {
    const api = gridRef.current?.api;
    if (!api || api.isDestroyed() || stretchColumns) return;
    api.autoSizeAllColumns();
    setContentWidth(visibleColumnsWidth(api));
  }, [isPhone, stretchColumns]);

  // Stretched columns are fitted again whenever the grid's width or its set
  // of visible columns changes: a different phoneColumns (a new report's
  // filters) changes the columns without changing the width, and ag-grid
  // learns a new width from a ResizeObserver a frame after React lays the
  // page out, too late for an effect.
  const fitStretchedColumns = (
    e: GridSizeChangedEvent<TData> | DisplayedColumnsChangedEvent<TData>
  ) => {
    if (stretchColumns) e.api.sizeColumnsToFit();
  };

  // fitCellContents sizes each column to its own content, but the grid's
  // wrapper div still stretches to fill its flex/grid parent by default —
  // this measures the columns' actual total width once they're sized, so
  // the wrapper (and its shadow) can shrink to match instead of leaving a
  // blank stretch of grid past the last column.
  const onFirstDataRendered = (params: FirstDataRenderedEvent<TData>) => {
    setContentWidth(visibleColumnsWidth(params.api));
  };

  // MUI's dark-mode Paper elevation shading is `linear-gradient(c, c)` — the
  // same color at both stops, i.e. just a flat translucent white layer, not
  // a real gradient. That means it can be flattened exactly (not
  // approximated) via CSS color-mix, using MUI's own alpha formula rather
  // than a hand-picked RGB literal. Light mode has no elevation shading at
  // all — Paper's background stays flat regardless of elevation.
  // palette.mode, not useColorScheme's mode, which is 'system' until the
  // user picks one.
  const elevatedBackground =
    theme.palette.mode === 'dark'
      ? `color-mix(in srgb, #fff ${getOverlayAlpha(elevation) * 100}%, ${theme.palette.background.paper})`
      : theme.palette.background.paper;

  const myTheme = themeMaterial
    // Material's default cell editor mimics the classic underlined
    // Material Design text field. Swap to the bordered input style
    // themeQuartz/Alpine/Balham use instead for its border/background
    // treatment.
    .withPart(inputStyleBordered)
    .withPart(compactCellEditing)
    .withParams({
      accentColor: theme.palette.info.main,
      foregroundColor: theme.palette.text.primary,
      headerTextColor: theme.palette.text.primary,
      browserColorScheme: theme.palette.mode,
      wrapperBorderRadius: theme.shape.borderRadius,
      textColor: theme.palette.text.primary,
      borderColor: theme.palette.divider,
      fontFamily: theme.typography.fontFamily,
      fontSize: theme.typography.body2.fontSize,
      backgroundColor: elevatedBackground,
      rowHeight: isPhone ? 48 : undefined,
      headerHeight: isPhone ? 48 : undefined,
      // Material's own themeMaterialParams() hard-codes inputHeight to
      // max(iconSize, fontSize) + spacing * 3, taller than rowHeight's own
      // formula (spacing * 3.75 * rowVerticalPaddingScale, but against
      // cellFontSize instead of fontSize) — the mismatch is what forces the
      // cell to grow during editing, independent of border/shadow styling.
      // Locking it to rowHeight's own (already-computed) value fixes that
      // regardless of how rowHeight itself is configured.
      inputHeight: { ref: 'rowHeight' },
    });

  return (
    <Box
      sx={{
        height,
        width: contentWidth && !fillWidth && !phoneLayout ? `${contentWidth}px` : '100%',
        maxWidth: '100%',
        mx: align === 'center' ? 'auto' : 0,
        boxShadow: flat ? 'none' : theme.shadows[elevation],
        // Matches wrapperBorderRadius above, so the shadow follows the same
        // rounded shape ag-grid's own wrapper already renders.
        borderRadius: `${theme.shape.borderRadius}px`,
      }}
    >
      <AgGridReact<TData>
        ref={gridRef}
        theme={myTheme}
        rowData={rowData}
        columnDefs={shownColumns}
        defaultColDef={
          isPhone
            ? {
                suppressMovable: true,
                resizable: false,
                suppressHeaderMenuButton: true,
              }
            : undefined
        }
        getRowId={getRowId}
        // Checkboxes and tap-to-edit would fight tap-to-open on a phone
        rowSelection={isPhone ? undefined : rowSelection}
        singleClickEdit={singleClickEdit && !isPhone}
        // Otherwise a cell stays "editing" (just visually unfocused) when
        // the user clicks entirely outside the grid, instead of committing.
        stopEditingWhenCellsLoseFocus
        loading={isLoading}
        pagination={isPhone ? false : true}
        paginationPageSize={pageSize}
        paginationPageSizeSelector={pageSizeOptions}
        autoSizeStrategy={stretchColumns ? { type: 'fitGridWidth' } : { type: 'fitCellContents' }}
        onFirstDataRendered={onFirstDataRendered}
        onGridSizeChanged={fitStretchedColumns}
        onDisplayedColumnsChanged={fitStretchedColumns}
        noRowsOverlayComponent={NoRowsOverlay}
        activeOverlay={isError ? ErrorOverlay : undefined}
        activeOverlayParams={isError ? ({ errorMessage } satisfies ErrorOverlayProps) : undefined}
        onRowClicked={(e) => {
          // The open button's click reaches the row too, and ag-grid's row
          // listener runs before React's, so the button can't stop it.
          const target = e.event?.target;
          if (target instanceof Element && target.closest(`[col-id="${OPEN_COLUMN_ID}"]`)) return;
          onRowClicked?.(e);
        }}
        onCellDoubleClicked={(e) => {
          onCellDoubleClicked?.(e);
          if (!isPhone && e.data)
            onRowOpen?.(e.data, e.event instanceof MouseEvent ? e.event : undefined);
        }}
        onCellValueChanged={onCellValueChanged}
      />
    </Box>
  );
}
