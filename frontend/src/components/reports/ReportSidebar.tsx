import { useState } from 'react';
import type { RegistryResponse, QueryCondition } from '../../types';
import { Button, Divider, Stack } from '@mui/material';
import { FilterBox } from './FilterBox';

type ReportSidebarProps = {
  fields: RegistryResponse;
  initialConditions: QueryCondition[];
  onSubmit: (conditions: QueryCondition[]) => void;
  isFetching: boolean;
};
// Holds the draft conditions. It mounts only once the fields have loaded, so
// useState's initial value already has the conditions parsed from the URL.
export const ReportSidebar = ({
  fields,
  initialConditions,
  onSubmit,
  isFetching,
}: ReportSidebarProps) => {
  // A copy, so edits to the draft can't reach computedConditions (the query key).
  const [conditions, setConditions] = useState<QueryCondition[]>(() => [...initialConditions]);

  return (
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
        onClick={() => onSubmit(conditions)}
      >
        Generate Report
      </Button>
      <Divider />
      {fields.map((field) => (
        <FilterBox
          key={field.key}
          field={field}
          condition={initialConditions.find((c) => c.field === field.key)}
          setConditions={setConditions}
        />
      ))}
    </Stack>
  );
};
