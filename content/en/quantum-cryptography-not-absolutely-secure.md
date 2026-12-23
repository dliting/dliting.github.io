---
slug: quantum-cryptography-not-absolutely-secure
title: "Why Quantum Cryptography Is Not Absolutely Secure"
date: 2026-09-05
series: Quantum Computing
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/164398457
  date: 2026-09-05
translated: 2026-12-23
---

When people hear "quantum cryptography", their first reaction is usually: this is absolutely secure — use it and nobody can break it.

But the truth is not nearly that magical. Quantum cryptography is not an "impregnable safe"; it is a key with an anti-counterfeiting feature. It blocks most clandestine eavesdropping, yet it cannot dodge schemes like "forged identity" or "compromised trust root".

Today, in plain language and from the basics to the core, let's work through it: can quantum cryptography be broken? How? And where exactly does its risk differ from that of traditional cryptography?

## 1. First, the basics: what exactly is quantum cryptography?

No heavy jargon — two everyday analogies explain the core of it.

### 1. Quantum cryptography is, in essence, "minting an anti-counterfeit key"

When we browse, pay, or message, the heart of the matter is delivering a "key" — like the key to a delivery box: only whoever holds the key can open the box and read the contents.

Traditional cryptography relies on hard math problems for security: multiplying two huge primes is easy, but factoring the product back is prohibitively hard. An ordinary computer would take decades, so the key is safe.

Quantum cryptography is different — it leans on the "magic rules" of quantum physics, not on math:

- Quanta have a quirk: the moment you measure or peek at one, its state instantly changes (like sneaking a touch of a glowing firefly — it flies off at once, and you can never recover the way it was);
- There is another rule: quanta cannot be copied perfectly (like trying to copy a one-of-a-kind treasure map — the copy is always fake, missing the key details).

Quantum cryptography (technically, quantum key distribution) exploits these two rules to produce a key that exposes anyone who eavesdrops on it.

### 2. Understanding quantum entanglement via "twin telepathy"

Quantum entanglement is actually quite easy to grasp:

It is like a pair of twins: even with one on Earth and one on Mars, the moment the Earth twin makes a move, the Mars twin reacts in the same instant.

Entangled particles behave the same way:

- before measurement, their state is "fuzzy" (neither 0 nor 1);
- once one side is measured, the other's state is fixed instantly;
- but you can measure only once — after that the state is "locked in", and the original entanglement can never be restored.

## 2. The two attack paths against quantum cryptography: the physical layer is nearly impossible — the trust root is the real vital spot

Quantum cryptography's security has two layers: absolute security at the physical layer, and the vulnerabilities of real-world deployment. To break it, there is no need to attack the quantum link itself — going around it is the most effective route.

### Path 1: breaking the physical layer? That amounts to breaking the laws of physics — nearly impossible

If someone tries to tamper with the physical link of the quantum transmission itself, they have essentially no chance.

For example:

1. Alice and Bob each hold one of a pair of entangled quanta, to generate a key.
2. The eavesdropper Eve, wanting to listen in, must first intercept Alice's quantum and measure its state.
3. But measuring instantly "locks in" the quantum, destroying the original entanglement.
4. Left with no choice, Eve sends a forged "fake quantum" to Bob.

But this fake quantum and Alice's real one are not "twins" at all — there is no telepathy between them. When Alice and Bob compare keys using the same "measurement scheme" (like the twins' agreed-upon moves), they will find: the results don't match!

Say Alice measures 0 and Bob measures 1 — the comparison alone reveals tampering, and that key is discarded on the spot.

Put plainly, eavesdropping on the quantum transmission is like sneaking a touch of an anti-counterfeit key: one touch and the anti-counterfeiting shatters — it cannot be hidden. Physical-layer attacks are all but fantasy.

### Path 2: compromising the "trust root"? That is the real key to breaking quantum cryptography

By now you may have sensed it: quantum cryptography doesn't eliminate the risk — it relocates it.

- The risk point of traditional cryptography is the key itself — an eavesdropper can intercept the key, or brute-force the math problem to obtain it.
- Quantum cryptography solves that problem, but moves the risk onto "identity authentication" — the trust root.

**What is a "trust root"?**

In plain words: the core authority that verifies "who you are".

When we pay by bank card, the bank is the trust root; for encrypted communication online, the certificate authority (CA) is the trust root — its job is to confirm "the party you're talking to is genuine, not a con artist".

Quantum cryptography must depend on this trust root; once it is compromised, quantum cryptography counts for nothing.

**The most effective attack: man-in-the-middle (MITM)**

With a concrete scenario, let's see exactly how this attack works:

- **Scenario**: Alice and Bob want to communicate securely, using quantum cryptography.
- **Attacker**: Eve (the man in the middle)

The attack, step by step (plain-language version):

1. **First "split" Alice and Bob's quanta**: Eve intercepts the quantum transmission between Alice and Bob — not to eavesdrop, but to establish independent quantum keys with each side:
   - Eve ↔ Alice: a normal quantum key K1 is generated (Alice believes she is talking to Bob; the quantum measurements look perfectly normal, nothing seems wrong);
   - Eve ↔ Bob: a normal quantum key K2 is generated (Bob believes he is talking to Alice; likewise nothing seems wrong).
2. **Compromise the trust root (the certificate authority)**: after generating their keys, Alice and Bob must compare a small portion of the key with the certificate authority to confirm "nobody is eavesdropping". Eve attacks the CA, or hijacks the classical communication channel between Alice/Bob and the CA (the network, servers), and forges identity information:
   - telling Alice: "I am the certificate authority; your key is fine" (in reality it is authentication information forged by Eve);
   - telling Bob: "I am the certificate authority; your key is fine".
3. **Impersonate identities, relay the data**: from then on, Alice encrypts with K1 and sends to Bob; Eve takes the data, decrypts with K1, reads it, re-encrypts with K2 and passes it to Bob; Bob's encrypted traffic gets the same treatment in reverse.

**The end result**: Alice and Bob believe the whole time that their communication is absolutely secure — the key comparison matches perfectly, no flaws anywhere. Yet Eve has obtained everything — the equivalent of secretly opening the delivery box, reading the contents, then repackaging it and sending it on.

**Compared with traditional cryptography: the risk is the same in essence**

Many people feel quantum cryptography is "ten thousand times safer" than traditional cryptography, but from a risk standpoint the two are the same medicine in a different bottle:

| Cryptography | Core risk point | Key to breaking it |
|---|---|---|
| Traditional | key interception, private-key leaks, CA compromise | steal the key, forge identity, compromise the CA |
| Quantum | forged CA, faked identity information on the classical channel | build keys with each side separately, forge identity, compromise the CA |

In short: traditional cryptography fears "the key being stolen"; quantum cryptography fears "the ID being forged". Either way, the moment the core identity-verification link fails, the encryption fails.

## 3. Beyond the trust root: smaller loopholes that still leave room

Besides compromising the trust root, real-world quantum cryptography has some engineering-level weak spots — not problems of physical law, but exploitable ways to "break" deployed quantum cryptography in practice.

**Side-channel attacks: guessing information from "details"**

Real quantum devices are not perfect: transmitting quantum signals involves intensity fluctuations and noise. By analyzing these "unremarkable details", an attacker can quietly siphon off a little key information — not enough to break the whole key, but enough to lower its security. Like guessing someone's password: you don't know the password itself, but from the rhythm of their breathing and the force of their keystrokes as they type it, you slowly piece together part of it.

**Transmission loss: cutting off the key supply**

Quantum signals attenuate as they travel through fiber or air (like parcels going missing on the way), so fewer usable keys get generated. An attacker can deliberately jam the quantum transmission to worsen the loss, leaving Alice and Bob without enough secure key material — effectively a denial-of-service attack that prevents communication from proceeding.

**Pre-shared key leaks: a small hazard of the trust root**

Quantum cryptography sometimes uses a short "pre-shared key" for identity authentication (like a secret passphrase agreed in advance). If that passphrase leaks, an attacker can forge identity and mount the man-in-the-middle attack — this too is a form of trust-root risk.

## 4. Summary: quantum cryptography is not a "master security lock" — it is "one piece of the security puzzle"

To close, the key point in one line:

**Quantum cryptography guarantees "nobody can secretly intercept your key" — it cannot guarantee "the party you're talking to is who you think they are".**

Its value is enormous:

- it eliminates the deadliest problem of traditional cryptography — link eavesdropping;
- and it withstands the future quantum-computer attacks on traditional cryptography (a quantum computer could crack the classic factoring problem in an instant).

But it is by no means the ultimate answer of "absolute security". Genuinely secure communication needs quantum cryptography combined with traditional cryptography, identity authentication, and trust-root management — like a house: quantum cryptography is the "burglar-proof window", identity authentication is the "doorman at the gate"; only when both hold does the house become truly safe.
