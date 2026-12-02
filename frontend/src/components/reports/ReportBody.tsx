import type { QueryCondition, RegistryResponse } from '../../types';
import { Drawer, Fab } from '@mui/material';
import { useIsPhone } from '../shared/useIsPhone';
import { useState } from 'react';
import { ReportSidebar } from './ReportSidebar';
import { FilterList } from '@mui/icons-material';
import { isCompleteCondition } from './reportUrl';

type ReportBodyParams = {
  fields: RegistryResponse;
  initialConditions: QueryCondition[];
  onSubmit: (conditions: QueryCondition[]) => void;
  isFetching: boolean;
};

// Holds the draft conditions. It mounts only once the fields have loaded, so
// useState's initial value already has the conditions parsed from the URL.
export const ReportBody = ({
  fields,
  initialConditions,
  onSubmit,
  isFetching,
}: ReportBodyParams) => {
  const [open, setOpen] = useState(false);
  const [draftConditions, setDraftConditions] = useState([...initialConditions]);
  const [focused, setFocused] = useState<string | null>(null);
  const fullScreen = !useIsPhone();

  const handleSubmit = () => {
    setOpen(false);
    onSubmit(
      draftConditions.filter((c) => {
        const field = fields.find((f) => f.key === c.field);
        const operation = field?.operations.find((o) => o.key === c.op);
        if (!field) return false;
        return isCompleteCondition(c, operation);
      })
    );
  };

  return (
    <>
      <Drawer
        variant={fullScreen ? 'permanent' : 'temporary'}
        open={open}
        anchor={fullScreen ? 'left' : 'bottom'}
        sx={{
          width: fullScreen ? 275 : undefined,
          flexShrink: 0,
          '& .MuiDrawer-paper': {
            position: fullScreen ? 'relative' : undefined, // Keeps the drawer in the flex document flow
            bgcolor: fullScreen ? 'transparent' : undefined,
            maxHeight: fullScreen ? 'auto' : '66dvh',
          },
        }}
        ModalProps={{
          keepMounted: true,
        }}
        onClose={() => setOpen(false)}
      >
        <ReportSidebar
          fields={fields}
          draftConditions={draftConditions}
          setDraftConditions={setDraftConditions}
          onSubmit={handleSubmit}
          isFetching={isFetching}
          focused={focused}
          setFocused={setFocused}
        />
      </Drawer>
      {!fullScreen && (
        <Fab
          sx={{ position: 'absolute', bottom: 16, right: 16 }}
          onClick={() => setOpen((prev) => !prev)}
        >
          <FilterList />
        </Fab>
      )}
    </>
  );
};
