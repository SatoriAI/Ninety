export const en = {
  'error.unexpected': 'Something went wrong on our side. Try again in a moment.',
  'error.unreachable': 'The server cannot be reached. Check your connection and try again.',
  'health.heading': 'API status',
  'health.loading': 'Checking the API',
  'health.privacyLink': 'Privacy',
  'notFound.body': 'The address may be mistyped, or the page may have moved.',
  'notFound.heading': 'Page not found',
  'notFound.homeLink': 'Go to the home page',

  // In reading order, so that the page can be reviewed as a text.
  'privacy.heading': 'Privacy',
  'privacy.draft':
    'Draft. This page describes how Ninety is designed to work. The service is not finished, and this text can change before launch.',
  'privacy.operator.heading': 'Who runs Ninety',
  'privacy.operator.independent':
    'Ninety is an independent service that works with Hevy. It is not made or endorsed by Hevy.',
  'privacy.operator.contactPlaceholder':
    'PLACEHOLDER: who is responsible for Ninety, and how to contact them about your data.',
  'privacy.access.heading': 'What Ninety asks Hevy for',
  'privacy.access.intro':
    'When you connect your Hevy account, Hevy asks you to allow three things:',
  'privacy.access.workouts':
    'Read your workouts. Ninety uses what you lifted to calculate your next session. It never creates, edits or deletes a workout.',
  'privacy.access.routines':
    'Read and change your routines. Ninety writes your sessions into Hevy as routines. The permission covers all your routines, but Ninety changes only the ones it created.',
  'privacy.access.exercises':
    'Read exercises. Ninety uses them to match each lift in your program to the right exercise in Hevy.',
  'privacy.access.nothingElse': 'Ninety does not ask for anything else.',
  'privacy.stored.heading': 'What Ninety stores',
  'privacy.stored.program':
    'Your program: the program you chose, your training maxes, where you are in the cycle, your units, plates and settings, and which Hevy folder and routines Ninety created.',
  'privacy.stored.tokens':
    'The tokens that let Ninety use your Hevy account. They are encrypted and stay on the server. Your browser, your phone and any AI assistant only get a separate Ninety token.',
  'privacy.stored.changeLog':
    'A change log: each change Ninety made in Hevy, with your routine and program before and after it and the calculation behind it. You need it to check a change and to undo it. Hevy copies the values of a finished workout into its routine, so the saved routine can contain the weights and reps of your last workout. The calculation can contain them too.',
  'privacy.stored.identifiers':
    'Your Hevy user ID and the IDs of workouts that Hevy tells Ninety about. They link a workout to your account, make sure it is counted only once, and let Ninety process a workout again if something went wrong.',
  'privacy.stored.notifications':
    'The notification Hevy sends when you finish a workout. It holds a workout ID and your user ID. Ninety keeps it for 14 days so that a failed delivery can be replayed, and removes it sooner if you disconnect Hevy.',
  'privacy.stored.pushTokens':
    'Later, when there are iPhone and Android apps: a push token, which is needed to send notifications to your phone.',
  'privacy.notStored.heading': 'What Ninety does not store',
  'privacy.notStored.workouts':
    'Your workout history as such. Ninety reads a workout to calculate from it, and the workout itself stays in Hevy. What Ninety does keep from your workouts is listed above.',
  'privacy.notStored.bodyMeasurements': 'Body measurements. Ninety never asks Hevy for them.',
  'privacy.location.heading': 'Where it is stored',
  'privacy.location.host': 'The Ninety server and its database run on Railway, a hosting provider.',
  'privacy.location.regionPlaceholder':
    'PLACEHOLDER: the region where the server and the database are hosted.',
  'privacy.retention.heading': 'How long it is kept',
  'privacy.retention.duration':
    'Ninety deletes each recorded notification from Hevy after 14 days. It keeps the rest for as long as your Hevy account is connected.',
  'privacy.retention.deletion':
    'When you disconnect Hevy or delete your Ninety account, everything Ninety stores about you is removed, including your Hevy tokens, your program and the change log.',
  'privacy.retention.routines':
    'Routines that Ninety already wrote stay in your Hevy account. Ninety cannot delete them, so remove them in Hevy if you no longer want them.',
  'privacy.retention.backupsPlaceholder':
    'PLACEHOLDER: whether database backups are made, and how long removed data stays in them.',
  'privacy.limits.heading': 'What Ninety never does with your data',
  'privacy.limits.combining': 'Combine it with the data of other users.',
  'privacy.limits.selling': 'Sell it.',
  'privacy.limits.training': 'Use it to train AI models.',
  'privacy.assistants.heading': 'AI assistants',
  'privacy.assistants.noModel':
    'Ninety runs no AI model of its own. Your weights come from fixed arithmetic that you can repeat by hand.',
  'privacy.assistants.optional':
    'You can choose to connect your own AI assistant to Ninety. It can then read your program, your next session, the calculations and the change log. It can also prepare a change as a proposal, apply a proposal that was prepared earlier, and undo the last change, unless you switch writes off in the settings.',
  'privacy.assistants.provider':
    'What Ninety returns to the assistant goes to the company that provides it. The terms of that company decide how long it keeps the data and what else it does with it, including whether it trains AI models on it. Ninety has no control over that.',
  'privacy.homeLink': 'Go to the home page',
} as const;
