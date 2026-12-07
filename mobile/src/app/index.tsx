
import { StyleSheet, Text, View, Pressable, StatusBar } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

export default function HomeScreen() {
  return (
    <SafeAreaView style={styles.container}>
      <StatusBar barStyle="dark-content" />

      <View style={styles.header}>
        <View>
          <Text style={styles.logo}>சகா</Text>
          <Text style={styles.brand}>SAHAA</Text>
        </View>
        <View style={styles.profileCircle}>
          <Text style={styles.profileText}>S</Text>
        </View>
      </View>

      <View style={styles.welcome}>
        <Text style={styles.greeting}>Hello there!</Text>
        <Text style={styles.heading}>
          A little conversation{'\n'}can brighten your day.
        </Text>
        <Text style={styles.subtitle}>
          I'm here whenever you feel like talking.
          No rush, no judgement. Just a little companionship.
        </Text>
      </View>

      <View style={styles.voiceSection}>
        <Pressable
          style={({ pressed }) => [
            styles.voiceButton,
            pressed && styles.voiceButtonPressed,
          ]}
          onPress={() => {}}
          accessibilityRole="button"
          accessibilityLabel="Start a voice conversation"
        >
          <Text style={styles.micIcon}>🎙</Text>
        </Pressable>
        <Text style={styles.voiceTitle}>Let's talk</Text>
        <Text style={styles.voiceHint}>Tap to start a conversation</Text>
      </View>

      <View style={styles.promptCard}>
        <Text style={styles.promptLabel}>A LITTLE THOUGHT</Text>
        <Text style={styles.promptText}>
          "What's one little thing that made you smile today?"
        </Text>
      </View>

      <View style={styles.footer}>
        <Text style={styles.footerText}>
          Your space. Your stories. Your Sahaa.
        </Text>
      </View>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: '#FFF9F2',
    paddingHorizontal: 25,
  },
  header: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    paddingTop: 18,
  },
  logo: {
    fontSize: 27,
    color: '#765A83',
    fontWeight: '700',
  },
  brand: {
    fontSize: 10,
    letterSpacing: 4,
    color: '#947D9D',
    marginTop: 2,
  },
  profileCircle: {
    width: 43,
    height: 43,
    borderRadius: 22,
    backgroundColor: '#EDE3EF',
    alignItems: 'center',
    justifyContent: 'center',
  },
  profileText: {
    fontSize: 17,
    color: '#765A83',
    fontWeight: '600',
  },
  welcome: {
    marginTop: 65,
  },
  greeting: {
    fontSize: 17,
    color: '#A17E8D',
    marginBottom: 12,
  },
  heading: {
    fontSize: 31,
    lineHeight: 40,
    fontWeight: '600',
    color: '#40364A',
  },
  subtitle: {
    fontSize: 15,
    lineHeight: 24,
    color: '#817784',
    marginTop: 17,
    maxWidth: 320,
  },
  voiceSection: {
    alignItems: 'center',
    marginTop: 55,
  },
  voiceButton: {
    width: 112,
    height: 112,
    borderRadius: 56,
    backgroundColor: '#80668D',
    justifyContent: 'center',
    alignItems: 'center',
    elevation: 7,
    shadowColor: '#80668D',
    shadowOpacity: 0.22,
    shadowRadius: 14,
    shadowOffset: { width: 0, height: 6 },
  },
  voiceButtonPressed: {
    opacity: 0.8,
    transform: [{ scale: 0.96 }],
  },
  micIcon: {
    fontSize: 39,
  },
  voiceTitle: {
    fontSize: 21,
    fontWeight: '600',
    color: '#40364A',
    marginTop: 19,
  },
  voiceHint: {
    fontSize: 13,
    color: '#9A8D9C',
    marginTop: 6,
  },
  promptCard: {
    backgroundColor: '#F0E8F0',
    padding: 21,
    borderRadius: 19,
    marginTop: 48,
  },
  promptLabel: {
    fontSize: 10,
    letterSpacing: 2,
    color: '#947D9D',
    fontWeight: '700',
  },
  promptText: {
    fontSize: 16,
    lineHeight: 25,
    color: '#57465F',
    marginTop: 12,
  },
  footer: {
    marginTop: 'auto',
    alignItems: 'center',
    paddingVertical: 20,
  },
  footerText: {
    fontSize: 12,
    color: '#A99DAA',
  },
});
