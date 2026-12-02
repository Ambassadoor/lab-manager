import { useQuery } from '@tanstack/react-query';
import { reportKeys, reportQueryKeys } from '../../api/queryKeys';
import { getFields, runReport } from '../../api/reports';
import {
  Alert,
  Box,
  Button,
  Container,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  Grow,
  List,
  ListItem,
} from '@mui/material';
import { PageHeader } from '../shared/PageHeader';
import { useMemo, useState } from 'react';
import type { ContainerReport, QueryCondition } from '../../types';
import { useSearchParams } from 'react-router-dom';
import { definitionToParam, paramToDefinition, URLParamError } from './reportUrl';
import { ReportBody } from './ReportBody';
import { DataTable } from '../shared/DataTable';
import type { ColDef } from 'ag-grid-community';

export const Reports = () => {
  const [searchparams, setSearchParams] = useSearchParams();
  const [open, setOpen] = useState(false);
  const [focused, setFocused] = useState<ContainerReport | null>(null);
  const [click, setClick] = useState<{ x: number; y: number } | undefined>();

  const {
    data: fields,
    isPending,
    isError,
    error,
    refetch,
  } = useQuery({
    queryKey: reportKeys.fields(),
    queryFn: getFields,
  });

  const computedConditions = useMemo((): { conditions: QueryCondition[]; errors: Error[] } => {
    if (!fields) return { conditions: [], errors: [] };
    const conditions: (QueryCondition | undefined)[] = [];
    const errors: URLParamError[] = [];
    fields.forEach((f) => {
      try {
        conditions.push(paramToDefinition(searchparams, f));
      } catch (error) {
        if (error instanceof URLParamError) {
          errors.push(error);
        } else {
          throw new Error('An unknown error occurred while parsing the url parameters', {
            cause: error,
          });
        }
      }
    });

    return { conditions: conditions.filter((pc) => pc !== undefined), errors: errors };
  }, [fields, searchparams]);

  const handleSubmitQuery = (conditions: QueryCondition[]) => {
    setSearchParams(definitionToParam(conditions));
  };

  const {
    data: report,
    isFetching,
    isPending: reportIsPending,
    isError: reportIsError,
    error: reportError,
    fetchStatus: reportFetchStatus,
  } = useQuery({
    queryKey: reportQueryKeys.reports(computedConditions.conditions),
    queryFn: () => runReport({ conditions: computedConditions.conditions }),
    enabled:
      fields !== undefined &&
      computedConditions.conditions.length > 0 &&
      computedConditions.errors.length === 0,
  });

  return (
    <Container
      maxWidth={false}
      disableGutters
      sx={{ display: 'flex', flexDirection: 'column', overflow: 'hidden', flex: 1, minHeight: 0 }}
    >
      <Container
        maxWidth={false}
        sx={{ borderBottom: '1px solid lightGray', pl: 2 }}
        disableGutters
      >
        {isError && (
          <Alert
            action={
              <Button color="inherit" size="small" onClick={() => refetch()}>
                Retry
              </Button>
            }
            severity="error"
            sx={{ mr: 2 }}
          >
            There was an issue loading the report filters: {error.message}
          </Alert>
        )}
        {computedConditions.errors.length > 0 && (
          <Alert severity="error" sx={{ mr: 2 }}>
            {`There was an issue parsing the URL parameters: [ ${computedConditions.errors.map((e) => e.message).join(', ')} ]`}
          </Alert>
        )}
        <PageHeader title="Reports" subtitle="Generate and manage reports." />
      </Container>
      {!isPending && !isError && fields && (
        <Box sx={{ display: 'flex', position: 'relative', flex: 1, minHeight: 0 }}>
          {/* The key remounts the body when the URL changes (Back/Forward),
                so its filters show the report on screen. */}
          <ReportBody
            key={searchparams.toString()}
            fields={fields}
            initialConditions={computedConditions.conditions}
            onSubmit={handleSubmitQuery}
            isFetching={isFetching}
          />
          <Box sx={{ flex: 1, overflowY: 'hidden' }}>
            <DataTable<ContainerReport>
              height="stretch"
              align="start"
              rowData={report}
              phoneColumns={computedConditions.conditions.map((c) => c.field)}
              columnDefs={fields.map<ColDef>((f) => {
                return {
                  field: f.key,
                  headerName: f.label,
                  cellStyle: { display: 'flex', alignItems: 'center' },
                };
              })}
              pageSize={50}
              isLoading={reportIsPending && reportFetchStatus !== 'idle'}
              isError={reportIsError}
              errorMessage={reportError instanceof Error ? reportError.message : undefined}
              onRowOpen={(data, event) => {
                if (event) {
                  const x = event.clientX;
                  const y = event.clientY;
                  setClick({ x, y });
                }
                setFocused(data);
                setOpen(true);
              }}
            />
          </Box>
          {focused && (
            <Dialog
              open={open}
              onClose={() => setOpen(false)}
              slots={{ transition: Grow }}
              slotProps={{
                transition: click
                  ? {
                      onEnter: (node) => {
                        node.style.transformOrigin = `${click?.x - node.offsetLeft}px ${click?.y - node.offsetTop}px`;
                      },
                    }
                  : undefined,
              }}
            >
              <DialogTitle>Summary</DialogTitle>
              <DialogContent>
                <List>
                  {fields.map((f) => {
                    const value = focused[f.key as keyof ContainerReport] ?? '';
                    return (
                      <ListItem key={f.key} sx={{ color: value === '' ? 'gray' : 'inherit' }}>
                        {f.label}: {value}
                      </ListItem>
                    );
                  })}
                </List>
              </DialogContent>
              <DialogActions>
                <Button onClick={() => setOpen(false)}>Close</Button>
              </DialogActions>
            </Dialog>
          )}
        </Box>
      )}
    </Container>
  );
};
