import { memo } from 'react';
import type { RegistryResponse, QueryCondition } from '../../types';
import { Button, Divider, Stack } from '@mui/material';
import { FilterBox } from './FilterBox';

type ReportSidebarProps = {
  fields: RegistryResponse;
  draftConditions: QueryCondition[];
  setDraftConditions: React.Dispatch<React.SetStateAction<QueryCondition[]>>;
  onSubmit: () => void;
  isFetching: boolean;
  focused: string | null;
  setFocused: React.Dispatch<React.SetStateAction<string | null>>;
};
export const ReportSidebar = memo(
  ({
    fields,
    draftConditions,
    setDraftConditions,
    onSubmit,
    isFetching,
    focused,
    setFocused,
  }: ReportSidebarProps) => {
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
          onClick={() => onSubmit()}
        >
          Generate Report
        </Button>
        <Divider />
        {fields.map((field) => (
          <FilterBox
            key={field.key}
            focused={focused}
            setFocused={setFocused}
            field={field}
            condition={draftConditions.find((c) => c.field === field.key)}
            setConditions={setDraftConditions}
          />
        ))}
      </Stack>
    );
  }
);
