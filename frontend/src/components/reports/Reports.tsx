import { useQuery } from '@tanstack/react-query';
import { reportKeys, reportQueryKeys } from '../../api/queryKeys';
import { getFields, runReport } from '../../api/reports';
import {
  Accordion,
  AccordionActions,
  AccordionDetails,
  AccordionSummary,
  Alert,
  Box,
  Button,
  Container,
  Divider,
  Drawer,
  IconButton,
  InputAdornment,
  MenuItem,
  Select,
  Stack,
  TextField,
  Typography,
} from '@mui/material';
import { PageHeader } from '../shared/PageHeader';
import { useState } from 'react';
import type { RegistryResponse, RegistryField, QueryCondition, ContainerReport } from '../../types';
import { Clear, FilterAlt } from '@mui/icons-material';
import { DataTable } from '../shared/DataTable';
import type { ColDef } from 'ag-grid-community';

type reportInputParams = {
  operation: Operation;
  add: (condition: QueryCondition) => void;
  field: RegistryField;
  setConditions: React.Dispatch<React.SetStateAction<QueryCondition[]>>;
};
const ReportInput = ({ operation, add, field, setConditions }: reportInputParams) => {
  const [value, setValue] = useState<string | number | boolean | string[]>('');

  const removeCondition = (field: RegistryField) => {
    setConditions((prev) => prev.filter((c) => c.field !== field.key));
  };
  const handleChange = (value: string | number | boolean | string[]) => {
    setValue(value);

    const condition = {
      field: field.key,
      op: operation.key,
    };

    if (operation.value_kind === 'none') {
      add(condition);
      return;
    }

    if (value === '' || (Array.isArray(value) && value.filter((v) => v !== '').length === 0)) {
      removeCondition(field);
      return;
    }

    let formatted;
    if (operation.value_kind === 'boolean') formatted = value === 'true';
    else if (operation.value_kind === 'number' && !Number.isNaN(Number(value)))
      formatted = Number(value);
    else if (operation.value_kind === 'text' && typeof value === 'string') formatted = value.trim();
    else if (operation.value_kind === 'choices' && Array.isArray(value))
      formatted = value.filter((v) => v !== '');

    add({ ...condition, value: formatted ?? value });
  };

  const handleClear = () => {
    setValue('');
    removeCondition(field);
  };

  switch (operation.value_kind) {
    case 'text':
    case 'number':
    case 'date':
      return (
        <TextField
          value={value}
          onChange={(e) => handleChange(e.target.value)}
          type={operation.value_kind}
          variant="outlined"
          slotProps={{
            input: {
              endAdornment: value && (
                <InputAdornment position="end">
                  <IconButton onClick={handleClear} edge="end" size="small">
                    <Clear fontSize="small" />
                  </IconButton>
                </InputAdornment>
              ),
            },
          }}
        ></TextField>
      );
    case 'boolean':
      return (
        <Select value={value ? value : ''} onChange={(e) => handleChange(e.target.value)}>
          <MenuItem value="true">True</MenuItem>
          <MenuItem value="false">False</MenuItem>
        </Select>
      );
    case 'choice':
      return (
        <Select
          value={typeof value === 'string' ? value : ''}
          onChange={(e) => handleChange(e.target.value)}
        >
          {field.choices &&
            field.choices.map((c, i) => (
              <MenuItem key={i} value={c.value}>
                {c.label}
              </MenuItem>
            ))}
        </Select>
      );
    case 'choices':
      return (
        <Select
          value={Array.isArray(value) ? value : [value.toString()]}
          multiple
          onChange={(e) => handleChange(e.target.value)}
        >
          {field.choices &&
            field.choices.map((c, i) => (
              <MenuItem key={i} value={c.value}>
                {c.label}
              </MenuItem>
            ))}
        </Select>
      );
    case 'none':
      return null;
  }
};

type Operation = RegistryResponse[number]['operations'][number];
type ValueTypesType = {
  [key: string]: Operation;
};

type FilterBoxProps = {
  field: RegistryField;
  valueTypes: ValueTypesType;
  setValueTypes: React.Dispatch<React.SetStateAction<ValueTypesType>>;
  add: (condition: QueryCondition) => void;
  setConditions: React.Dispatch<React.SetStateAction<QueryCondition[]>>;
};
const FilterBox = ({ field, valueTypes, setValueTypes, add, setConditions }: FilterBoxProps) => {
  const [open, setOpen] = useState(false);

  const handleOperatorSelect = (field: RegistryField, op: string) => {
    const operation = field.operations.find((o) => o.key === op);
    if (operation === undefined) return;
    setValueTypes((prev) => ({ ...prev, [field.key]: operation }));
    if (operation.value_kind === 'none')
      add({
        field: field.key,
        op: operation.key,
      });
    else setConditions((prev) => prev.filter((c) => c.field !== field.key));
  };

  const handleClear = (field: RegistryField) => {
    setValueTypes((prev) => {
      const { [field.key]: _, ...updated } = prev;
      return updated;
    });
    setConditions((prev) => prev.filter((c) => c.field !== field.key));
    setOpen(false);
  };

  return (
    <Accordion
      expanded={open}
      onChange={() => setOpen((prev) => !prev)}
      sx={{
        bgcolor: 'transparent',
      }}
      disableGutters
      square
      elevation={0}
    >
      <AccordionSummary expandIcon={<FilterAlt />}>
        <Typography component={'span'} variant="button">
          {field.label}
        </Typography>
      </AccordionSummary>
      <AccordionDetails>
        <Stack spacing={1}>
          <Select
            value={valueTypes[field.key] ? valueTypes[field.key].key : ''}
            onChange={(e) => {
              e.stopPropagation();
              handleOperatorSelect(field, e.target.value);
            }}
          >
            {field.operations.map((op) => (
              <MenuItem key={op.key} value={op.key}>
                {op.label}
              </MenuItem>
            ))}
          </Select>
          {valueTypes[field.key] && (
            <ReportInput
              key={valueTypes[field.key].key}
              operation={valueTypes[field.key]}
              add={add}
              field={field}
              setConditions={setConditions}
            />
          )}
        </Stack>
      </AccordionDetails>
      <AccordionActions>
        <Button onClick={() => handleClear(field)}>Clear</Button>
      </AccordionActions>
    </Accordion>
  );
};

export const Reports = () => {
  const [valueTypes, setValueTypes] = useState<ValueTypesType>({});
  const [conditions, setConditions] = useState<QueryCondition[]>([]);
  const [submitted, setSubmitted] = useState<QueryCondition[] | null>(null);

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

  const {
    data: report,
    isFetching,
    isPending: reportIsPending,
    isError: reportIsError,
    error: reportError,
    fetchStatus: reportFetchStatus,
  } = useQuery({
    queryKey: reportQueryKeys.reports(submitted!),
    queryFn: () => runReport({ conditions: submitted! }),
    enabled: submitted !== null,
  });

  const handleSubmitQuery = () => {
    setSubmitted(conditions);
  };

  const addCondition = (condition: QueryCondition) => {
    const index = conditions.findIndex((c) => c.field === condition.field);
    if (index === -1) setConditions((prev) => [...prev, condition]);
    else setConditions((prev) => prev.map((c, i) => (i === index ? condition : c)));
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
            <Stack
              sx={{
                flexWrap: 'no-wrap',
                alignContent: 'center',
                justifyContent: 'center',
              }}
            >
              <Button
                variant="contained"
                sx={{ margin: 1 }}
                disabled={isFetching}
                onClick={handleSubmitQuery}
              >
                Generate Report
              </Button>
              <Divider />
              {fields.map((field) => (
                <FilterBox
                  key={field.key}
                  field={field}
                  valueTypes={valueTypes}
                  setValueTypes={setValueTypes}
                  add={addCondition}
                  setConditions={setConditions}
                />
              ))}
            </Stack>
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
