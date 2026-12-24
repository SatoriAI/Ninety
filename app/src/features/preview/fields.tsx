import { useId } from 'react';
import { Pressable, StyleSheet, Text, TextInput, View } from 'react-native';

import { ErrorNote } from '@/components/ui';
import { colors, controlHeight, fontSizes, spacing } from '@/components/tokens';

type ChoiceProps<T> = {
  label: string;
  options: readonly { value: T; label: string }[];
  value: T;
  onChange: (value: T) => void;
  locked?: boolean;
  problems?: string[];
};

/** One of a few, as a row of buttons of which one is pressed. */
export function Choice<T extends string | number>(props: ChoiceProps<T>) {
  const { label, options, value, onChange, locked = false, problems } = props;
  const id = useId();
  return (
    <View
      role="group"
      aria-label={label}
      aria-describedby={id}
      style={[styles.field, styles.choice]}
    >
      <Text aria-hidden style={styles.label}>
        {label}
      </Text>
      <View style={styles.options}>
        {options.map((option) => {
          const pressed = option.value === value;
          return (
            <Pressable
              key={option.value}
              role="button"
              disabled={locked}
              aria-pressed={pressed}
              onPress={() => {
                if (!pressed) onChange(option.value);
              }}
              style={[
                styles.control,
                styles.option,
                pressed && styles.optionPressed,
                locked && styles.locked,
              ]}
            >
              <Text style={[styles.text, pressed && styles.textPressed]}>{option.label}</Text>
            </Pressable>
          );
        })}
      </View>
      <ProblemNotes id={id} problems={problems} />
    </View>
  );
}

type NumberFieldProps = {
  label: string;
  /** What the field belongs to, for somebody who does not see where it stands. */
  of: string;
  inputMode: 'decimal' | 'numeric';
  value: string;
  onChange: (typed: string) => void;
  onSubmit: () => void;
  locked: boolean;
  problems?: string[];
};

export function NumberField(props: NumberFieldProps) {
  const { label, of, inputMode, value, onChange, onSubmit, locked, problems } = props;
  const id = useId();
  return (
    <View style={styles.field}>
      <Text aria-hidden style={styles.text}>
        {label}
      </Text>
      <TextInput
        aria-label={`${of}: ${label}`}
        aria-describedby={id}
        aria-invalid={problems !== undefined}
        autoComplete="off"
        editable={!locked}
        inputMode={inputMode}
        value={value}
        onChangeText={onChange}
        onSubmitEditing={onSubmit}
        style={[
          styles.control,
          styles.text,
          problems && styles.controlWrong,
          locked && styles.locked,
        ]}
      />
      <ProblemNotes id={id} problems={problems} />
    </View>
  );
}

function ProblemNotes({ id, problems = [] }: { id: string; problems?: string[] }) {
  return (
    <View id={id}>
      {problems.map((problem) => (
        <ErrorNote key={problem}>{problem}</ErrorNote>
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  field: { gap: spacing.row },
  choice: { marginTop: spacing.row },
  label: { color: colors.text, fontSize: fontSizes.body, fontWeight: '700' },
  text: { color: colors.text, fontSize: fontSizes.body },
  options: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.row },
  control: {
    borderColor: colors.text,
    borderWidth: 1,
    minHeight: controlHeight,
    minWidth: controlHeight,
    padding: spacing.row,
  },
  controlWrong: { borderColor: colors.danger, borderWidth: 2 },
  locked: { opacity: 0.5 },
  option: { alignItems: 'center', justifyContent: 'center' },
  optionPressed: { backgroundColor: colors.text },
  textPressed: { color: colors.ground, fontWeight: '700' },
});
