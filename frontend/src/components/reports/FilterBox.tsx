import { memo } from 'react';
import type { RegistryField, QueryCondition } from '../../types';
import {
  Accordion,
  AccordionActions,
  AccordionDetails,
  AccordionSummary,
  Button,
  MenuItem,
  Select,
  Stack,
  Typography,
} from '@mui/material';
import { FilterAlt } from '@mui/icons-material';
import { ReportInput } from './ReportInput';
import { isCompleteCondition } from './reportUrl';

type FilterBoxProps = {
  field: RegistryField;
  condition: QueryCondition | undefined;
  setConditions: React.Dispatch<React.SetStateAction<QueryCondition[]>>;
  focused: string | null;
  setFocused: React.Dispatch<React.SetStateAction<RegistryField['key'] | null>>;
};

export const FilterBox = memo(
  ({ field, condition, setConditions, focused, setFocused }: FilterBoxProps) => {
    const value = condition?.value;
    const valueType = field.operations.find((o) => o.key === condition?.op);
    const populated = isCompleteCondition(condition, valueType);

    const handleOperatorSelect = (op: string) => {
      const operation = field.operations.find((o) => o.key === op);
      if (!operation) return;

      const kindChanged = valueType?.value_kind !== operation.value_kind;
      setConditions((prev) => {
        const existing = prev.find((c) => c.field === field.key);
        if (!existing) {
          return [...prev, { field: field.key, op }];
        }
        if (!kindChanged) {
          return prev.map((c) => (c === existing ? { ...c, op } : c));
        }
        return prev.map((c) => (c === existing ? { ...c, op, value: undefined } : c));
      });
    };

    const handleClear = () => {
      setFocused(null);
      setConditions((prev) => prev.filter((c) => c.field !== field.key));
    };

    const handleChange = (value: QueryCondition['value']) => {
      if (!valueType) return;
      setConditions((prev) =>
        prev.some((c) => c.field === field.key)
          ? prev.map((c) => (c.field === field.key ? { ...c, value } : c))
          : [...prev, { field: field.key, op: valueType.key, value: value }]
      );
    };

    return (
      <Accordion
        expanded={focused === field.key}
        onChange={() => {
          setFocused((prev) => (prev === field.key ? null : field.key));
        }}
        sx={{
          bgcolor: 'transparent',
        }}
        disableGutters
        square
        elevation={0}
      >
        <AccordionSummary expandIcon={<FilterAlt color={populated ? 'secondary' : 'inherit'} />}>
          <Typography component={'span'} variant="button">
            {field.label}
          </Typography>
        </AccordionSummary>
        <AccordionDetails>
          <Stack spacing={1}>
            <Select
              value={valueType ? valueType.key : ''}
              onChange={(e) => {
                e.stopPropagation();
                handleOperatorSelect(e.target.value);
              }}
            >
              {field.operations.map((op) => (
                <MenuItem key={op.key} value={op.key}>
                  {op.label}
                </MenuItem>
              ))}
            </Select>
            {valueType && (
              <ReportInput
                key={valueType.key}
                operation={valueType}
                field={field}
                value={value}
                onChange={handleChange}
              />
            )}
          </Stack>
        </AccordionDetails>
        <AccordionActions>
          <Button onClick={() => handleClear()}>Clear</Button>
        </AccordionActions>
      </Accordion>
    );
  }
);
