import { useQuery } from '@tanstack/react-query';
import { reportKeys, reportQueryKeys } from '../../api/queryKeys';
import { getFields, runReport } from '../../api/reports';
import { Alert, Box, Button, Container, Drawer } from '@mui/material';
import { PageHeader } from '../shared/PageHeader';
import { useMemo } from 'react';
import type { QueryCondition, ContainerReport } from '../../types';
import { DataTable } from '../shared/DataTable';
import type { ColDef } from 'ag-grid-community';
import { useSearchParams } from 'react-router-dom';
import { ReportSidebar } from './ReportSidebar';
import { definitionToParam, paramToDefinition, URLParamError } from './reportUrl';

export const Reports = () => {
  const [searchparams, setSearchParams] = useSearchParams();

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

  const handleSubmitQuery = (conditions: QueryCondition[]) => {
    setSearchParams(definitionToParam(conditions));
  };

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
        <Box
          sx={{
            display: 'flex',
            position: 'relative',
            flex: 1,
            minHeight: 0,
          }}
        >
          <Drawer
            variant="permanent"
            anchor="left"
            sx={{
              width: 275,
              flexShrink: 0,
              '& .MuiDrawer-paper': {
                position: 'relative', // Keeps the drawer in the flex document flow
                bgcolor: 'transparent',
              },
            }}
          >
            {/* The key remounts the sidebar when the URL changes (Back/Forward),
                so its filters show the report on screen. */}
            <ReportSidebar
              key={searchparams.toString()}
              fields={fields}
              initialConditions={computedConditions.conditions}
              onSubmit={handleSubmitQuery}
              isFetching={isFetching}
            />
          </Drawer>
          <Box sx={{ flex: 1, overflowY: 'hidden' }}>
            <DataTable<ContainerReport>
              height="stretch"
              align="start"
              rowData={report}
              columnDefs={fields.map<ColDef>((f) => {
                return { field: f.key, headerName: f.label };
              })}
              pageSize={50}
              isLoading={reportIsPending && reportFetchStatus !== 'idle'}
              isError={reportIsError}
              errorMessage={reportError instanceof Error ? reportError.message : undefined}
            />
          </Box>
        </Box>
      )}
    </Container>
  );
};
