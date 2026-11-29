# Fine-tuning a voice (Train page)

Fine-tuning trains a small LoRA adapter on 15 to 60 minutes of one speaker, so the voice sounds closer than zero-shot cloning. It uses OmniVoice's official LoRA recipe with single-GPU settings and switches to fp16 automatically on GPUs without bf16 (such as the Colab T4). Full-model fine-tuning is not exposed; LoRA rank up to 128 is the limit mentioned by the README, and the Train page sliders go to 64.

Search keywords (Urdu / Roman Urdu): training, fine tune, training kab rokna hai, early stop, adapter, ٹریننگ, ایڈاپٹر, کب روکنا ہے, dataset, checkpoint.

## 1. Prepare the dataset

1. Open Train. In Prepare your recordings enter a Voice name and Language and choose recordings (audio or video; long files are fine; formats include wav, mp3, m4a, flac, ogg).
2. Press Cut and transcribe. Each file is cleaned (if Clean noise is on), cut into 3 to 15 second clips at speech pauses and transcribed by Whisper. Clips where Whisper heard no speech or was very unsure are dropped.
3. You need at least 5 usable clips. Under 10 minutes of speech the app warns that a LoRA usually overfits or changes nothing; aim for 15 or more.
4. The best 5 to 10 second clip is saved as the voice reference in your library under the same name.
5. The data is split into train and test. When there are three or more source recordings, whole recordings are held out for testing so the test set cannot leak into training.

## 2. Check the transcripts and flags

Wrong text teaches wrong sounds. In Check the transcripts edit any wrong words. Clear a line to drop that clip. Press Save fixes.

Flagged clips get an orange border and a reason:

- Whisper was unsure (transcript may be wrong)
- very short clip (under 1.5 s) or very long clip (over 14 s)
- audio clips (too loud at the source)
- mostly silence
- more text than the audio can hold, or far less text than the audio length

Flags are heuristics: listen to flagged clips first.

## 3. Training settings

The Train page offers Steps, LoRA rank, Learning rate, Adapt (Attention + MLP stronger, or Attention only lighter), Resume from last checkpoint, and Stop early after.

The engine's presets, which you can copy into the sliders:

| Preset | Data | Steps | LoRA rank | Learning rate |
|---|---|---|---|---|
| Quick | about 15 min | 800 | 16 | 1e-4 |
| Standard | 20 to 40 min | 1500 | 32 | 1e-4 |
| Thorough | 40+ min | 3000 | 64 | 8e-5 |

The page defaults to 1500 steps, rank 32, learning rate 1e-4 and Attention + MLP. LoRA alpha is set to twice the rank. Checkpoints are saved every 250 steps by default (the API field `save_every`, minimum 50) and the last four are kept; the page does not change this.

## 4. Start, watch, stop

1. Press Train on your dataset. A live loss chart and log appear. A falling loss is good; a flat line means more data helps more than more steps.
2. The estimate line under the buttons shows warnings and a time. A time appears only from speed measured in an earlier run on this machine, never a guess.
3. Press Stop at any time; checkpoints saved so far are kept.
4. Out of memory: lower the batch tokens in the API (`batch_tokens`, default 4096, allowed 1024 to 8192); on the free T4 expect about an hour or more.

## Early stop

Set Stop early after to 3 or 5 checks without improvement. Each time the test loss is measured, training counts whether it improved; after that many checks in a row without improvement it stops itself and keeps the checkpoints. Never means use all steps.

## 5. Pick the best checkpoint

Open Pick the best checkpoint and press Compare checkpoints (wait for training to finish first). The app renders held-out test sentences with the base model and with every checkpoint, scores each by voice match and word error, and exports the winner as your adapter. The score is voice match minus 1.5 times word error. The table shows the base model score so you can see the gain.

## 6. Use and manage adapters

1. In the shared bar at the top choose your adapter under Fine-tuned adapter.
2. In Your adapters pick one to see its base model, export date, size and training summary.
3. Download .zip to back it up or Delete to remove it (its dataset and training run are kept).

## Adapters are tied to the base model

A trained adapter works only with the base model it was trained on (OmniVoice, `k2-fsa/OmniVoice` unless `VOICE_CLONER_MODEL` was changed). Choosing another model with an adapter selected returns an error, and the interface locks the model to the base when an adapter is chosen. Fallback models are not used with adapters.

## Measure before and after

`python -m voice_cloner eval --voice NAME --label baseline` renders 12 fixed sentences per language and records mean voice match, word error, counts of badges and time. Run it again after training with the adapter, then `python -m voice_cloner eval --compare RUN_A RUN_B`. Lower word error and higher voice match are better. The Compare page does the same for one text you type.

## Troubleshooting

- "Prepare a dataset with this name first": run step 1 with the same name.
- Whisper could not load: dataset preparation needs it.
- Adapter sounds worse than base: compare checkpoints; an early checkpoint may win, or the data may be too small or noisy.
- Training does not start: check that `omnivoice` training dependencies and `accelerate` are installed.
