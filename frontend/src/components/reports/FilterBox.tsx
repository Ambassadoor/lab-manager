import { memo, useState } from 'react';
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

type FilterBoxProps = {
  field: RegistryField;
  condition: QueryCondition | undefined;
  setConditions: React.Dispatch<React.SetStateAction<QueryCondition[]>>;
};

export const FilterBox = memo(({ field, condition, setConditions }: FilterBoxProps) => {
  const [open, setOpen] = useState(condition?.field === field.key);
  const [valueType, setValueType] = useState(field.operations.find((o) => o.key === condition?.op));
  const [value, setValue] = useState(condition?.value);

  const handleOperatorSelect = (op: string) => {
    const operation = field.operations.find((o) => o.key === op);
    if (!operation) return;

    const kindChanged = valueType?.value_kind !== operation.value_kind;

    if (kindChanged) setValue(undefined);
    setValueType(operation);

    setConditions((prev) => {
      const existing = prev.find((c) => c.field === field.key);
      if (!existing) {
        // An operator that takes no value is a complete condition by itself.
        return operation.value_kind === 'none' ? [...prev, { field: field.key, op }] : prev;
      }
      if (!kindChanged) return prev.map((c) => (c === existing ? { ...c, op } : c));
      if (operation.value_kind === 'none')
        return prev.map((c) => (c === existing ? { field: field.key, op } : c));
      // The old value doesn't fit, so drop the condition until a new one is entered.
      return prev.filter((c) => c !== existing);
    });
  };

  const handleClear = () => {
    setOpen(false);
    setValue(undefined);
    setValueType(undefined);
    setConditions((prev) => prev.filter((c) => c.field !== field.key));
  };

  const handleChange = (value: QueryCondition['value']) => {
    setValue(value);
    if (!valueType) return;
    if (
      value === undefined ||
      value === null ||
      value === '' ||
      (Array.isArray(value) && value.length === 0)
    ) {
      setConditions((prev) => prev.filter((c) => c.field !== field.key));
      return;
    }
    setConditions((prev) =>
      prev.some((c) => c.field === field.key)
        ? prev.map((c) => (c.field === field.key ? { ...c, value } : c))
        : [...prev, { field: field.key, op: valueType.key, value: value }]
    );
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
});
